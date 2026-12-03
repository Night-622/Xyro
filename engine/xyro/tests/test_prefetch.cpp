#include "test.h"
#include "xyro_prefetch.h"

#include "ggml-alloc.h"
#include "ggml-backend.h"
#include "ggml-cpu.h"
#include "ggml.h"

#include <cstring>
#include <vector>

TEST(layer_of_reads_weight_and_node_names) {
    CHECK(xyro_layer_of("blk.12.ffn_gate_exps.weight") == 12);
    CHECK(xyro_layer_of("blk.0.ffn_down_exps.weight") == 0);
    CHECK(xyro_layer_of("ffn_moe_topk-61") == 61);
    CHECK(xyro_layer_of("output.weight") == -1);
    CHECK(xyro_layer_of("ffn_moe_topk") == -1);
    CHECK(xyro_layer_of(nullptr) == -1);
}

static ggml_context * small_ctx() {
    ggml_init_params p = {16 * 1024 * 1024, nullptr, false};
    return ggml_init(p);
}

TEST(expert_ranges_cover_each_selected_expert_and_merge_neighbours) {
    ggml_context * ctx = small_ctx();
    ggml_tensor * gate = ggml_new_tensor_3d(ctx, GGML_TYPE_F32, 4, 2, 8);   // 8 experts of 32 bytes
    ggml_tensor * down = ggml_new_tensor_3d(ctx, GGML_TYPE_F32, 2, 4, 8);
    CHECK(gate->nb[2] == 32);
    std::vector<xyro_range> r = xyro_expert_ranges({gate, down}, {1, 2, 5});
    CHECK(r.size() == 4);                                    // {1,2} merged, {5}, for both tensors
    CHECK(r[0].addr == (const char *) gate->data + 32 && r[0].size == 64);
    CHECK(r[1].addr == (const char *) gate->data + 160 && r[1].size == 32);
    CHECK(r[2].addr == (const char *) down->data + 32 && r[2].size == 64);
    CHECK(xyro_expert_ranges({gate}, {9}).empty());          // out of range: ignored
    ggml_free(ctx);
}

TEST(selected_experts_reads_the_router_ids) {
    ggml_context * ctx = small_ctx();
    ggml_tensor * ids = ggml_new_tensor_2d(ctx, GGML_TYPE_I32, 2, 3);   // 2 experts for each of 3 tokens
    int32_t v[] = {4, 1, 4, 7, 0, 1};
    std::memcpy(ids->data, v, sizeof v);
    std::set<int> got = xyro_selected_experts(ids);
    CHECK(got == std::set<int>({0, 1, 4, 7}));
    ggml_free(ctx);
}

TEST(callback_prefetches_the_chosen_experts_of_that_layer) {
    ggml_backend_t cpu = ggml_backend_cpu_init();
    ggml_init_params p = {64 * ggml_tensor_overhead() + ggml_graph_overhead(), nullptr, true};
    ggml_context * ctx = ggml_init(p);
    ggml_tensor * w = ggml_new_tensor_3d(ctx, GGML_TYPE_F32, 64, 16, 8);     // 8 experts of 4 KiB
    ggml_set_name(w, "blk.3.ffn_up_exps.weight");
    ggml_tensor * x = ggml_new_tensor_3d(ctx, GGML_TYPE_F32, 64, 1, 1);
    ggml_tensor * ids = ggml_new_tensor_2d(ctx, GGML_TYPE_I32, 2, 1);
    ggml_set_name(ids, "ffn_moe_topk-3");
    ggml_tensor * mm = ggml_mul_mat_id(ctx, w, x, ids);
    ggml_backend_buffer_t buf = ggml_backend_alloc_ctx_tensors(ctx, cpu);
    int32_t chosen[] = {2, 6};
    ggml_backend_tensor_set(ids, chosen, 0, sizeof chosen);

    xyro_prefetch_reset();
    CHECK(!xyro_prefetch_cb(mm, true, nullptr));     // learns layer 3's expert weights, doesn't stop there
    CHECK(xyro_prefetch_cb(ids, true, nullptr));     // wants to see the router's choice
    CHECK(xyro_prefetch_cb(ids, false, nullptr));    // ...and carries on after prefetching
    xyro_prefetch_stats s = xyro_prefetch_get_stats();
    CHECK(s.calls == 1);
    CHECK(s.bytes == 2 * w->nb[2]);

    ggml_set_name(ids, "ffn_moe_topk-4");            // a layer it hasn't seen weights for: nothing to do
    CHECK(xyro_prefetch_cb(ids, false, nullptr));
    CHECK(xyro_prefetch_get_stats().calls == 1);

    ggml_backend_buffer_free(buf);
    ggml_free(ctx);
    ggml_backend_free(cpu);
}

TEST(callback_skips_huge_batches) {
    ggml_backend_t cpu = ggml_backend_cpu_init();
    ggml_init_params p = {64 * ggml_tensor_overhead(), nullptr, true};
    ggml_context * ctx = ggml_init(p);
    ggml_tensor * w = ggml_new_tensor_3d(ctx, GGML_TYPE_F32, 8, 8, 128);
    ggml_set_name(w, "blk.1.ffn_gate_exps.weight");
    ggml_tensor * x = ggml_new_tensor_3d(ctx, GGML_TYPE_F32, 8, 1, 100);
    ggml_tensor * ids = ggml_new_tensor_2d(ctx, GGML_TYPE_I32, 1, 100);
    ggml_set_name(ids, "ffn_moe_topk-1");
    ggml_tensor * mm = ggml_mul_mat_id(ctx, w, x, ids);
    ggml_backend_buffer_t buf = ggml_backend_alloc_ctx_tensors(ctx, cpu);
    std::vector<int32_t> all(100);
    for (int i = 0; i < 100; i++) all[i] = i;                // a long prompt touches nearly every expert
    ggml_backend_tensor_set(ids, all.data(), 0, all.size() * sizeof(int32_t));

    xyro_prefetch_reset();
    xyro_prefetch_cb(mm, true, nullptr);
    CHECK(xyro_prefetch_cb(ids, false, nullptr));
    CHECK(xyro_prefetch_get_stats().calls == 0 && xyro_prefetch_get_stats().skipped == 1);

    ggml_backend_buffer_free(buf);
    ggml_free(ctx);
    ggml_backend_free(cpu);
}

TEST(callback_releases_the_previous_layers_experts) {
    ggml_backend_t cpu = ggml_backend_cpu_init();
    ggml_init_params p = {64 * ggml_tensor_overhead(), nullptr, true};
    ggml_context * ctx = ggml_init(p);
    ggml_tensor * w0 = ggml_new_tensor_3d(ctx, GGML_TYPE_F32, 64, 16, 8);
    ggml_set_name(w0, "blk.0.ffn_up_exps.weight");
    ggml_tensor * w1 = ggml_new_tensor_3d(ctx, GGML_TYPE_F32, 64, 16, 8);
    ggml_set_name(w1, "blk.1.ffn_up_exps.weight");
    ggml_tensor * x = ggml_new_tensor_3d(ctx, GGML_TYPE_F32, 64, 1, 1);
    ggml_tensor * ids0 = ggml_new_tensor_2d(ctx, GGML_TYPE_I32, 2, 1);
    ggml_set_name(ids0, "ffn_moe_topk-0");
    ggml_tensor * ids1 = ggml_new_tensor_2d(ctx, GGML_TYPE_I32, 2, 1);
    ggml_set_name(ids1, "ffn_moe_topk-1");
    ggml_tensor * mm0 = ggml_mul_mat_id(ctx, w0, x, ids0);
    ggml_tensor * mm1 = ggml_mul_mat_id(ctx, w1, x, ids1);
    ggml_backend_buffer_t buf = ggml_backend_alloc_ctx_tensors(ctx, cpu);
    int32_t chosen[] = {1, 5};
    ggml_backend_tensor_set(ids0, chosen, 0, sizeof chosen);
    ggml_backend_tensor_set(ids1, chosen, 0, sizeof chosen);

    xyro_prefetch_reset();
    xyro_prefetch_cb(mm0, true, nullptr);
    xyro_prefetch_cb(mm1, true, nullptr);
    xyro_prefetch_cb(ids0, false, nullptr);
    CHECK(xyro_prefetch_get_stats().released == 0);          // layer 0 is still about to be used
    xyro_prefetch_cb(ids1, false, nullptr);                   // layer 1 starts: layer 0 is done with
    CHECK(xyro_prefetch_get_stats().released == 2 * w0->nb[2]);

    ggml_backend_buffer_free(buf);
    ggml_free(ctx);
    ggml_backend_free(cpu);
}

TEST(touching_pages_with_several_threads_stays_inside_the_ranges) {
    // Several small ranges spread over different threads' shares: a share that ends before a range
    // starts must not read past the ranges (this crashed xyro-server once).
    std::vector<char> a(10 * 4096), b(3 * 4096), c(7 * 4096);
    std::vector<xyro_range> ranges = {{a.data(), a.size()}, {b.data(), b.size()}, {c.data(), c.size()}};
    for (int n : {1, 2, 3, 4, 8, 32}) {
        xyro_touch_ranges(ranges, n);
    }
    CHECK(true);
}

TEST(guessing_scores_experts_like_the_router) {
    ggml_init_params p = {1024 * 1024, nullptr, false};
    ggml_context * ctx = ggml_init(p);
    ggml_tensor * w = ggml_new_tensor_2d(ctx, GGML_TYPE_F32, 2, 4);      // 4 experts, 2 inputs
    float wv[] = {1, 0,   0, 1,   1, 1,   -1, 0};
    std::memcpy(w->data, wv, sizeof wv);
    const float h[] = {2, 1};                                             // logits: 2, 1, 3, -2
    CHECK(xyro_guess_experts(w, h, nullptr, false, 2) == std::set<int>({0, 2}));
    CHECK(xyro_guess_experts(w, h, nullptr, true, 1) == std::set<int>({2}));
    ggml_tensor * bias = ggml_new_tensor_1d(ctx, GGML_TYPE_F32, 4);       // bias decides between close ones
    float bv[] = {0, 0.5f, 0, 0.9f};
    std::memcpy(bias->data, bv, sizeof bv);
    // sigmoid: 0.88, 0.73, 0.95, 0.12 -> + bias: 0.88, 1.23, 0.95, 1.02
    CHECK(xyro_guess_experts(w, h, bias, true, 2) == std::set<int>({1, 3}));
    ggml_tensor * q = ggml_new_tensor_2d(ctx, GGML_TYPE_F16, 2, 4);       // quantized routers are read too
    ggml_fp16_t qv[8];
    for (int i = 0; i < 8; i++) qv[i] = ggml_fp32_to_fp16(wv[i]);
    std::memcpy(q->data, qv, sizeof qv);
    CHECK(xyro_guess_experts(q, h, nullptr, false, 2) == std::set<int>({0, 2}));
    ggml_free(ctx);
}

#include "test.h"
#include "xyro_tiers.h"

#include "ggml-alloc.h"
#include "ggml-backend.h"
#include "ggml.h"

#include <cstring>
#include <vector>

static ggml_backend_dev_t find_xyro() {
    ggml_backend_dev_t found = nullptr;
    int count = 0;
    for (size_t i = 0; i < ggml_backend_dev_count(); i++) {
        ggml_backend_dev_t d = ggml_backend_dev_get(i);
        if (std::strcmp(ggml_backend_dev_name(d), "XYRO") == 0) {
            found = d;
            count++;
        }
    }
    return count == 1 ? found : nullptr;
}

TEST(device_is_registered_once) {
    xyro_register();
    xyro_register();
    ggml_backend_dev_t d = find_xyro();
    CHECK(d != nullptr);
    if (!d) return;
    CHECK(ggml_backend_dev_type(d) == GGML_BACKEND_DEVICE_TYPE_ACCEL);
    ggml_backend_buffer_type_t buft = ggml_backend_dev_buffer_type(d);
    CHECK(std::strcmp(ggml_backend_buft_name(buft), "XYRO_PINNED") == 0);
    CHECK(ggml_backend_buft_is_host(buft));
}

TEST(pinned_buffer_holds_tensor_data) {
    xyro_register();
    ggml_init_params ip = {16 * ggml_tensor_overhead(), nullptr, true};
    ggml_context * ctx = ggml_init(ip);
    ggml_tensor * t = ggml_new_tensor_1d(ctx, GGML_TYPE_F32, 300000);
    ggml_set_name(t, "blk.0.attn_q.weight");
    ggml_backend_buffer_t buf = ggml_backend_alloc_ctx_tensors_from_buft(ctx, xyro_pinned_buffer_type());
    CHECK(buf != nullptr);
    if (buf) {
        CHECK(ggml_backend_buffer_is_host(buf));
        std::vector<float> in(300000), out(300000);
        for (size_t i = 0; i < in.size(); i++) in[i] = (float) i * 0.5f;
        ggml_backend_tensor_set(t, in.data(), 0, ggml_nbytes(t));
        ggml_backend_tensor_get(t, out.data(), 0, ggml_nbytes(t));
        CHECK(std::memcmp(in.data(), out.data(), ggml_nbytes(t)) == 0);
        CHECK(((const float *) t->data)[12345] == 12345 * 0.5f);   // the CPU reads it directly
        CHECK(xyro_pinned_locked_bytes() + xyro_pinned_unlocked_bytes() >= ggml_nbytes(t));
        ggml_backend_buffer_free(buf);
    }
    ggml_free(ctx);
}

TEST(device_never_claims_to_compute) {
    xyro_register();
    ggml_backend_dev_t d = find_xyro();
    if (!d) return;
    ggml_init_params ip = {16 * ggml_tensor_overhead(), nullptr, true};
    ggml_context * ctx = ggml_init(ip);
    ggml_tensor * a = ggml_new_tensor_2d(ctx, GGML_TYPE_F32, 64, 64);
    ggml_tensor * b = ggml_new_tensor_2d(ctx, GGML_TYPE_F32, 64, 1);
    ggml_tensor * mm = ggml_mul_mat(ctx, a, b);
    CHECK(!ggml_backend_dev_supports_op(d, mm));
    CHECK(ggml_backend_dev_supports_buft(d, xyro_pinned_buffer_type()));
    ggml_backend_t backend = ggml_backend_dev_init(d, nullptr);       // llama.cpp starts one for each accelerator
    CHECK(backend != nullptr);
    if (backend) ggml_backend_free(backend);
    ggml_free(ctx);
}

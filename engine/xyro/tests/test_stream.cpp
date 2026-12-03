#include "test.h"
#include "xyro_stream.h"

#include "ggml.h"

#include <cstdio>
#include <cstring>
#include <string>
#include <vector>

TEST(expert_pages_mirror_the_file_layout) {
    // tensor at file offset 12345 (page offset 57), experts of 10000 bytes
    const uint64_t off = 12345, nb2 = 10000;
    xyro_page_span s0 = xyro_expert_pages(off, nb2, 0);
    CHECK(s0.first == 0 && s0.count == 3);            // bytes 57..10057 of the window -> pages 0..2
    xyro_page_span s1 = xyro_expert_pages(off, nb2, 1);
    CHECK(s1.first == 2 && s1.count == 3);            // 10057..20057 -> pages 2..4 (page 2 shared)
    CHECK(xyro_window_page_file_offset(off, 2) == 12288 + 8192);  // page-aligned start 12288 + 2 pages
    CHECK(xyro_window_data_offset(off) == 57);
}

static std::string temp_file_with(const std::vector<unsigned char> & bytes) {
    const char * tmp = std::getenv("TEMP");
    std::string path = std::string(tmp ? tmp : ".") + "\\xyro-stream-test.bin";
    FILE * f = std::fopen(path.c_str(), "wb");
    std::fwrite(bytes.data(), 1, bytes.size(), f);
    std::fclose(f);
    return path;
}

TEST(streamer_maps_only_the_chosen_experts_with_the_files_bytes) {
    if (!xyro_stream_available()) {
        std::printf("  (skipped: this account can't lock pages in memory)\n");
        return;
    }
    // a fake model file: 12345 bytes of header, then 4 experts of 10000 bytes, then padding
    const uint64_t off = 12345, nb2 = 10000;
    std::vector<unsigned char> file(off + 4 * nb2 + 8192);
    for (size_t i = 0; i < file.size(); i++) file[i] = (unsigned char) ((i * 2654435761u) >> 13);
    const std::string path = temp_file_with(file);

    ggml_init_params p = {64 * 1024 * 1024, nullptr, false};
    ggml_context * ctx = ggml_init(p);
    ggml_tensor * w = ggml_new_tensor_3d(ctx, GGML_TYPE_I8, 100, 100, 4);   // nb2 = 10000
    ggml_set_name(w, "blk.0.ffn_up_exps.weight");
    std::memcpy(w->data, file.data() + off, 4 * nb2);                     // what the memory map shows
    void * original = w->data;

    xyro_streamer s;
    CHECK(s.open_file(path) == 0);
    s.add_tensor("blk.0.ffn_up_exps.weight", 0, off);
    CHECK(s.start(8 * 1024 * 1024));                   // 8 MB pool
    CHECK(s.load_layer(0, {w}, {1, 3}));
    CHECK(w->data != original);
    const unsigned char * d = (const unsigned char *) w->data;
    CHECK(std::memcmp(d + 1 * nb2, file.data() + off + 1 * nb2, nb2) == 0);
    CHECK(std::memcmp(d + 3 * nb2, file.data() + off + 3 * nb2, nb2) == 0);
    xyro_stream_stats st = s.stats();
    CHECK(st.bytes_read >= 2 * nb2 && st.pages_hit == 0);

    // the same experts again: served from the pool, nothing read
    CHECK(s.load_layer(0, {w}, {3, 1}));
    CHECK(std::memcmp((const unsigned char *) w->data + 3 * nb2, file.data() + off + 3 * nb2, nb2) == 0);
    CHECK(s.stats().bytes_read == st.bytes_read && s.stats().pages_hit > 0);

    // expert 2 (shares a page with 1 and 3)
    CHECK(s.load_layer(0, {w}, {2}));
    CHECK(std::memcmp((const unsigned char *) w->data + 2 * nb2, file.data() + off + 2 * nb2, nb2) == 0);

    // too many experts for the pool: refused, data back on the memory map
    s.restore({w});
    CHECK(w->data == original);

    s.close();
    ggml_free(ctx);
    std::remove(path.c_str());
}

TEST(streamer_refuses_tensors_it_does_not_know) {
    xyro_streamer s;
    ggml_init_params p = {1024 * 1024, nullptr, false};
    ggml_context * ctx = ggml_init(p);
    ggml_tensor * w = ggml_new_tensor_3d(ctx, GGML_TYPE_I8, 16, 16, 4);
    ggml_set_name(w, "blk.0.ffn_up_exps.weight");
    void * original = w->data;
    CHECK(!s.load_layer(0, {w}, {1}));                // not started, no index: nothing changes
    CHECK(w->data == original);
    ggml_free(ctx);
}

TEST(read_ahead_fills_the_next_layer_while_this_one_computes) {
    if (!xyro_stream_available()) {
        std::printf("  (skipped: this account can't lock pages in memory)\n");
        return;
    }
    const uint64_t nb2 = 10000, off0 = 12345, off1 = off0 + 4 * nb2 + 777;
    std::vector<unsigned char> file(off1 + 4 * nb2 + 8192);
    for (size_t i = 0; i < file.size(); i++) file[i] = (unsigned char) ((i * 2246822519u) >> 11);
    const std::string path = temp_file_with(file);

    ggml_init_params p = {64 * 1024 * 1024, nullptr, false};
    ggml_context * ctx = ggml_init(p);
    ggml_tensor * w0 = ggml_new_tensor_3d(ctx, GGML_TYPE_I8, 100, 100, 4);
    ggml_tensor * w1 = ggml_new_tensor_3d(ctx, GGML_TYPE_I8, 100, 100, 4);
    ggml_set_name(w0, "blk.0.ffn_up_exps.weight");
    ggml_set_name(w1, "blk.1.ffn_up_exps.weight");
    std::memcpy(w0->data, file.data() + off0, 4 * nb2);
    std::memcpy(w1->data, file.data() + off1, 4 * nb2);

    xyro_streamer s;
    CHECK(s.open_file(path) == 0);
    s.add_tensor("blk.0.ffn_up_exps.weight", 0, off0);
    s.add_tensor("blk.1.ffn_up_exps.weight", 0, off1);
    CHECK(s.start(8 * 1024 * 1024));
    // first use of each tensor is checked against the map, without read-ahead
    CHECK(s.load_layer(1, {w1}, {0}));
    CHECK(s.load_layer(0, {w0}, {1}));

    // layer 0 computing: guess layer 1 will want experts 2 and 3
    s.prefetch_layer(1, {w1}, {2, 3}, s.seq());
    const xyro_stream_stats before = s.stats();
    CHECK(before.pages_ahead > 0);
    CHECK(s.load_layer(1, {w1}, {2, 3}));
    const xyro_stream_stats after = s.stats();
    CHECK(after.pages_read == before.pages_read);                  // nothing left to read
    CHECK(after.pages_ahead_used > 0);
    CHECK(std::memcmp((const unsigned char *) w1->data + 2 * nb2, file.data() + off1 + 2 * nb2, nb2) == 0);
    CHECK(std::memcmp((const unsigned char *) w1->data + 3 * nb2, file.data() + off1 + 3 * nb2, nb2) == 0);

    // a wrong guess: the missed expert is read then, and the bytes are right
    CHECK(s.load_layer(0, {w0}, {2}));
    s.prefetch_layer(1, {w1}, {1}, s.seq());
    CHECK(s.load_layer(1, {w1}, {0}));
    CHECK(std::memcmp((const unsigned char *) w1->data, file.data() + off1, nb2) == 0);

    // a stale guess (another layer loaded since) or one into the current layer's windows is ignored
    const uint64_t stale = s.seq();
    CHECK(s.load_layer(0, {w0}, {3}));
    const uint64_t ahead = s.stats().pages_ahead;
    s.prefetch_layer(1, {w1}, {3}, stale);
    s.prefetch_layer(0, {w0}, {0}, s.seq());
    CHECK(s.stats().pages_ahead == ahead);
    CHECK(std::memcmp((const unsigned char *) w0->data + 3 * nb2, file.data() + off0 + 3 * nb2, nb2) == 0);

    s.restore({w0, w1});
    s.close();
    ggml_free(ctx);
    std::remove(path.c_str());
}

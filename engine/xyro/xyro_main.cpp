// xyro-server: llama-server with Xyro's memory tiers registered before the model loads, and Xyro's expert
// prefetch hooked into the scheduler (XYRO_PREFETCH=0 turns the prefetch off, for comparisons).
#include "arg.h"
#include "common.h"
#include "log.h"
#include "xyro_prefetch.h"
#include "xyro_tiers.h"

#include <clocale>
#include <cstdio>
#include <cstdlib>
#include <cstring>

// from llama-server-impl (tools/server): the same start-up llama-server's own main does, but with the
// parsed settings in our hands so the eval callback can be set.
void server_stream_session_manager_start();
int llama_server(common_params & params, int argc, char ** argv);

int main(int argc, char ** argv) {
    for (int i = 1; i < argc; i++) {
        if (std::strcmp(argv[i], "--xyro-version") == 0) {
            std::printf("%s\n", xyro_engine_version());
            return 0;
        }
    }
    xyro_register();          // before the arguments are read, so XYRO_PINNED is a known memory type

    std::setlocale(LC_NUMERIC, "C");
    common_params params;
    common_init();
    server_stream_session_manager_start();
    if (!common_params_parse(argc, argv, params, LLAMA_EXAMPLE_SERVER)) {
        return 1;
    }
    const char * off = std::getenv("XYRO_PREFETCH");
    if (!(off && std::strcmp(off, "0") == 0) && !params.cb_eval) {
        params.cb_eval = xyro_prefetch_cb;
        params.cb_eval_user_data = nullptr;
        std::fprintf(stderr, "xyro: expert prefetch on\n");
    }
    if (params.cb_eval == xyro_prefetch_cb) {
        xyro_stream_setup(params.model.path.c_str());
    }
    llama_backend_init();
    llama_numa_init(params.numa);
    const int result = llama_server(params, argc, argv);
    common_log_flush(common_log_main());
    return result;
}

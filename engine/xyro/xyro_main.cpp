// xyro-server: llama-server with Xyro's memory tiers registered before the model loads.
#include "xyro_tiers.h"

#include <cstdio>
#include <cstring>

int llama_server(int argc, char ** argv);

int main(int argc, char ** argv) {
    for (int i = 1; i < argc; i++) {
        if (std::strcmp(argv[i], "--xyro-version") == 0) {
            std::printf("%s\n", xyro_engine_version());
            return 0;
        }
    }
    xyro_register();          // before llama-server reads -ot, so XYRO_PINNED is a known memory type
    return llama_server(argc, argv);
}

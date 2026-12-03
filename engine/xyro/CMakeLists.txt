# Xyro Engine code. Built as part of engine/CMakeLists.txt, or on its own (only the core and its
# tests, no llama.cpp) for fast test runs:  cmake -S engine/xyro -B engine/build/xyro-core
if (CMAKE_SOURCE_DIR STREQUAL CMAKE_CURRENT_SOURCE_DIR)
    cmake_minimum_required(VERSION 3.21)
    project(xyro_core LANGUAGES CXX)
    set(CMAKE_CXX_STANDARD 17)
    set(CMAKE_CXX_STANDARD_REQUIRED ON)
    enable_testing()
    set(XYRO_CORE_ONLY ON)
endif()

# xyro-core: expert cache policy and on-demand regions. No ggml or llama dependency.
add_library(xyro-core STATIC xyro_version.cpp xyro_cache.cpp xyro_region.cpp)
target_include_directories(xyro-core PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
if (MSVC)
    target_compile_options(xyro-core PRIVATE /W4 /utf-8)
endif()

add_executable(xyro-tests tests/test_main.cpp tests/test_cache.cpp)
target_link_libraries(xyro-tests PRIVATE xyro-core)
add_test(NAME xyro-tests COMMAND xyro-tests)

add_executable(xyro-region-tests tests/test_main.cpp tests/test_region.cpp)
target_link_libraries(xyro-region-tests PRIVATE xyro-core)
add_test(NAME xyro-region-tests COMMAND xyro-region-tests)

if (XYRO_CORE_ONLY)
    return()
endif()

# xyro-server: llama-server with Xyro's memory tiers registered first.
add_executable(xyro-server xyro_main.cpp)
target_include_directories(xyro-server PRIVATE ${PROJECT_SOURCE_DIR}/third_party/llama.cpp/ggml/src)
target_link_libraries(xyro-server PRIVATE llama-server-impl xyro-core ggml llama)

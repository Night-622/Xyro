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

# xyro-core: the expert cache policy. No ggml or llama dependency.
add_library(xyro-core STATIC xyro_version.cpp xyro_cache.cpp)
target_include_directories(xyro-core PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})
target_compile_definitions(xyro-core PUBLIC NOMINMAX WIN32_LEAN_AND_MEAN _CRT_SECURE_NO_WARNINGS)
if (MSVC)
    target_compile_options(xyro-core PRIVATE /W4 /utf-8)
endif()

add_executable(xyro-tests tests/test_main.cpp tests/test_cache.cpp)
target_link_libraries(xyro-tests PRIVATE xyro-core)
add_test(NAME xyro-tests COMMAND xyro-tests)

if (XYRO_CORE_ONLY)
    return()
endif()

# programs go next to llama.cpp's DLLs
set(CMAKE_RUNTIME_OUTPUT_DIRECTORY ${CMAKE_BINARY_DIR}/bin)

# xyro-tiers: the XYRO device and its memory types (needs ggml).
add_library(xyro-tiers STATIC xyro_tiers.cpp xyro_prefetch.cpp xyro_stream.cpp)
target_include_directories(xyro-tiers PRIVATE ${PROJECT_SOURCE_DIR}/third_party/llama.cpp/ggml/src)
target_link_libraries(xyro-tiers PUBLIC xyro-core ggml ggml-base)
if (MSVC)
    target_compile_options(xyro-tiers PRIVATE /W4 /utf-8)
endif()

add_executable(xyro-tiers-tests tests/test_main.cpp tests/test_tiers.cpp tests/test_prefetch.cpp tests/test_stream.cpp)
target_link_libraries(xyro-tiers-tests PRIVATE xyro-tiers)
add_test(NAME xyro-tiers-tests COMMAND xyro-tiers-tests)

# xyro-server: llama-server with Xyro's memory tiers registered first.
add_executable(xyro-server xyro_main.cpp)
target_link_libraries(xyro-server PRIVATE llama-server-impl xyro-tiers llama)

# Xyro Engine: the pinned llama.cpp (unchanged) plus Xyro's memory tiers.
# Build with scripts/build_engine.ps1 (CUDA 13.5, sm_86, VS 2026).
cmake_minimum_required(VERSION 3.21)
project(xyro_engine LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# llama.cpp as a subproject builds no tools by default: we need the server library and common.
set(LLAMA_BUILD_COMMON   ON  CACHE BOOL "" FORCE)
set(LLAMA_BUILD_TOOLS    ON  CACHE BOOL "" FORCE)
set(LLAMA_BUILD_SERVER   ON  CACHE BOOL "" FORCE)
set(LLAMA_BUILD_EXAMPLES OFF CACHE BOOL "" FORCE)
set(LLAMA_BUILD_TESTS    OFF CACHE BOOL "" FORCE)

add_subdirectory(third_party/llama.cpp)

enable_testing()
add_subdirectory(xyro)

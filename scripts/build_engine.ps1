# Builds Xyro Engine (xyro-server.exe, xyro-tests.exe) into engine\build\xyro with the same options as
# the baseline llama.cpp build: CUDA 13.5 for sm_86, Visual Studio 2026.
#   powershell -ExecutionPolicy Bypass -File scripts\build_engine.ps1 [-Configure]
param([switch]$Configure)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$cuda = "C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v13.5"
$build = Join-Path $root "engine\build\xyro"
$env:CUDA_PATH = $cuda

if ($Configure -or -not (Test-Path (Join-Path $build "CMakeCache.txt"))) {
    cmake -S (Join-Path $root "engine") -B $build -G "Visual Studio 18 2026" -A x64 -T "cuda=$cuda" `
        -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=86 -DGGML_NATIVE=ON -DLLAMA_CURL=OFF -DBUILD_SHARED_LIBS=ON
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
}
cmake --build $build --config Release --target xyro-server xyro-tests xyro-tiers-tests -- /m /v:minimal
exit $LASTEXITCODE

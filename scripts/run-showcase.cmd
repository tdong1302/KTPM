@echo off
setlocal

pushd "%~dp0.." >nul || exit /b 1

where uv >nul 2>&1 || (
    echo ERROR: uv is required to run the EventHub showcase.
    popd
    exit /b 1
)

uv run --frozen --extra dev python -m scripts.showcase %*
set "SHOWCASE_EXIT=%ERRORLEVEL%"
popd
exit /b %SHOWCASE_EXIT%

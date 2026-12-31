@echo off
setlocal
python -I -X utf8 -B "%~dp0runtime_paths.py" %*
exit /b %errorlevel%

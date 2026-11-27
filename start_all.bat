@echo off
chcp 65001 >nul
setlocal
title 慧眼农诊 · 一键启动

set ROOT=E:\现代信息\agri-smart-platform
set TOOLS=E:\现代信息\_tools
set MVN=%TOOLS%\apache-maven-3.9.9\bin\mvn.cmd
set MYSQLD=%TOOLS%\mariadb-11.4.14-winx64\bin\mysqld.exe
set MYINI=%TOOLS%\mariadb_data\my.ini
set PYDL=D:\Anaconda\envs\dl\python.exe

echo ============================================
echo   慧眼农诊 · 作物生长状态诊断平台
echo ============================================
echo.

REM ---------- 1. 数据库 ----------
echo [1/4] 检查数据库 (3306)...
netstat -ano | findstr ":3306" | findstr "LISTENING" >nul
if %errorlevel%==0 (
    echo       已在运行，跳过
) else (
    echo       启动 MariaDB...
    start "MariaDB" /min "%MYSQLD%" --defaults-file="%MYINI%" --console
    timeout /t 8 /nobreak >nul
)

REM ---------- 2. 视觉诊断服务 ----------
echo [2/4] 检查诊断服务 (5000)...
netstat -ano | findstr ":5000" | findstr "LISTENING" >nul
if %errorlevel%==0 (
    echo       已在运行，跳过
) else (
    echo       启动视觉诊断服务（模型预热约 10 秒）...
    start "CropDiagnosis" /min "%PYDL%" "%ROOT%\vision\diagnosis_service.py"
    timeout /t 12 /nobreak >nul
)

REM ---------- 3. 主后端 ----------
echo [3/4] 检查主后端 (9090)...
netstat -ano | findstr ":9090" | findstr "LISTENING" >nul
if %errorlevel%==0 (
    echo       已在运行，跳过
) else (
    echo       启动 Spring Boot 后端...
    start "Backend" /min cmd /c "cd /d %ROOT%\backend && set MAVEN_OPTS=-Dfile.encoding=UTF-8 && "%MVN%" spring-boot:run"
    echo       等待启动（约 30 秒）...
    timeout /t 32 /nobreak >nul
)

REM ---------- 4. 前端 ----------
echo [4/4] 检查前端 (8080)...
netstat -ano | findstr ":8080" | findstr "LISTENING" >nul
if %errorlevel%==0 (
    echo       已在运行，跳过
) else (
    echo       启动前端...
    start "Frontend" /min cmd /c "cd /d %ROOT%\frontend && npm run serve"
    timeout /t 10 /nobreak >nul
)

echo.
echo ============================================
echo   启动完成
echo ============================================
echo   前端页面 : http://localhost:8080
echo   作物诊断 : http://localhost:8080/crop-diagnosis
echo   接口文档 : http://localhost:9090/swagger-ui/index.html
echo   账号     : admin / admin123
echo ============================================
echo.

start http://localhost:8080/crop-diagnosis
endlocal

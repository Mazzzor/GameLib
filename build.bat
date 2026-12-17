@echo off
cd /d "%~dp0"
pip install -r requirements.txt
pip install pyinstaller
pyinstaller --noconsole --onefile --name "游戏库-私人游戏库" --icon app.ico main.py
echo.
echo 打包完成：dist\游戏库-私人游戏库.exe
pause

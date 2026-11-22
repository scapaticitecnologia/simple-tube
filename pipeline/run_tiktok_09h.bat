@echo off
cd /d "c:\Users\ripia\OneDrive\Documentos\projetos\simple-tube"
set PYTHONIOENCODING=utf-8
set AUTOPILOT_UNATTENDED=1
echo [SIMPLE-TUBE TIKTOK+SHORTS 09H] Iniciando slot da manha: %date% %time% >> pipeline\tiktok_runner.log
python pipeline\publishing\tiktok_slots_manager.py --slot 09h >> pipeline\tiktok_runner.log 2>&1
echo [SIMPLE-TUBE TIKTOK+SHORTS 09H] Concluido: %date% %time% >> pipeline\tiktok_runner.log

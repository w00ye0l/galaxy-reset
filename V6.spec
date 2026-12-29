# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec file for V6.py
# 사용법: pyinstaller V6.spec
import json
import re
with open('phone-app/galaxy-reset-update.json', encoding='utf-8') as source:
    app_version = json.load(source)['versionName']
if not re.fullmatch(r'\d+\.\d+\.\d+', app_version):
    raise ValueError('Invalid app version for Windows EXE name')
with open('nmap-bundle.json', encoding='utf-8') as source:
    nmap_files = [(item['file'], '.') for item in json.load(source)['apks']]

a = Analysis(
    ['V6.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('device_serial_map.json', '.'),
        ('S23.png', '.'),
        ('S24.png', '.'),
        ('S25.png', '.'),
        ('S26.png', '.'),
        ('nmap-bundle.json', '.'),
        ('filemanager.apk', '.'),
        ('filemanager-bundle.json', '.'),
        ('phone-app/galaxy-reset.apk', 'phone-app'),
        ('phone-app/shizuku.apk', 'phone-app'),
        ('phone-app/bundle.json', 'phone-app'),
        ('phone-app/SHIZUKU-LICENSE', 'phone-app'),
        ('locale_changer.dex', '.'),
        ('account_remover.dex', '.'),
        ('account_preparer.dex', '.'),
        ('wallpaper_setter.dex', '.'),
        ('recent_tasks_cleaner.dex', '.'),
        ('content_cleaner.dex', '.'),
        ('esim_manager.dex', '.'),
        ('storage_inspector.dex', '.'),
    ] + nmap_files,
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='갤럭시 초기화 v' + app_version.rsplit('.', 1)[-1],
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='reset_icon.ico',
)

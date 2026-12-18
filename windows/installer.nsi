; Homestream Server — Windows installer (NSIS).
; Build from this directory:  makensis installer.nsi
;
; Installs the server files to a user-chosen directory, registers the
; HomestreamServer Windows service (via the WinSW wrapper), asks for the
; music folder and the admin password, and puts a tray-app shortcut on the
; desktop. No silent installs: every page is interactive and the install
; directory is always asked for (never forced onto the system drive).
;
; Requires: PyInstaller output in ..\build\dist\HomestreamServer (see
; homestream-server.spec) plus the extras build.ps1 adds to it: winsw.exe
; (WinSW 2.x), icon.ico, web\dist (the SPA) and ffmpeg\.

Unicode true
!include "MUI2.nsh"
!include "StrFunc.nsh"
; Declared at top level (the only place the library's make-func check allows);
; afterwards the macros expand to calls of the generated functions anywhere.
${Using:StrFunc} StrRep
${Using:StrFunc} StrStr

!define VERSION "0.4.1"
Name "Homestream Server ${VERSION}"
OutFile "..\build\homestream-server-${VERSION}-x64-setup.exe"
InstallDir "$LOCALAPPDATA\Programs\Homestream"
RequestExecutionLevel admin ; service registration needs elevation (one UAC prompt)

!define SERVICE_NAME "HomestreamServer"
!define SERVICE_DISPLAY "Homestream Server"
; Default service SD + Authenticated Users (AU) may start/stop/query it:
; CC=QUERY_CONFIG LC=QUERY_STATUS RP=START WP=STOP. The tray app uses
; these rights without elevation.
!define SERVICE_SD "D:(A;;CCDCLCSWRPWPDTLOCRSDRCWDWO;;;BA)(A;;CCLCSWRPWPDTLOCRRC;;;SY)(A;;CCLCSWLOCRRC;;;IU)(A;;CCLCSWLOCRRC;;;SU)(A;;CCLCRPWP;;;AU)"

SetCompressor /SOLID lzma

!define MUI_ICON "..\desktop\src-tauri\icons\icon.ico"
!define MUI_UNICON "..\desktop\src-tauri\icons\icon.ico"
!define MUI_FINISHPAGE_RUN "$INSTDIR\HomestreamServer.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Запустить Homestream-сервер (значок в трее)"
!define MUI_FINISHPAGE_RUN_NOTCHECKED

Var MUSIC_DIR
Var ADMIN_PW
Var MUSIC_INPUT
Var PW_INPUT
Var PROGRAM_DATA_DIR

; ---- upgrade pre-fill (M8 updater) ----
; The tray app spawns the setup with /MUSICDIR:"<path>" so an upgrade does
; not force re-picking the music folder. Windows paths cannot contain a
; quote character, so stripping quotes is safe here.
Function .onInit
  ; $CMDLINE = full command line; /MUSICDIR:"<path>" is appended by the tray
  ${StrStr} $R1 $CMDLINE "/MUSICDIR:"
  StrCmp $R1 "" hsInitDone
  ${StrRep} $R1 $R1 "/MUSICDIR:" ""
  ${StrRep} $R1 $R1 '"' ""
  StrCmp $R1 "" hsInitDone
  StrCpy $MUSIC_DIR $R1
  hsInitDone:
FunctionEnd

; ---- pages ----
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
Page custom hsMusicPageCreate hsMusicPageLeave
Page custom hsPasswordPageCreate hsPasswordPageLeave
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Russian"

; ---------------------------------------------------------------------------
; Music folder page (required, user-picked — never defaulted silently)
; ---------------------------------------------------------------------------
Function hsMusicPageCreate
  !insertmacro MUI_HEADER_TEXT "Папка с музыкой" "Укажите папку с музыкальными файлами сервера"
  nsDialogs::Create 1018
  Pop $R0
  ${NSD_CreateLabel} 0 0 100% 24u "Папка с музыкой на этом компьютере (mp3, flac, ogg, m4a, wav, opus):"
  Pop $R1
  ${NSD_CreateText} 0 26u 75% 14u "$MUSIC_DIR"
  Pop $MUSIC_INPUT
  ${NSD_CreateBrowseButton} 77% 25u 23% 16u "Обзор..."
  Pop $R2
  ${NSD_OnClick} $R2 hsMusicBrowse
  nsDialogs::Show
FunctionEnd

Function hsMusicBrowse
  nsDialogs::SelectFolderDialog "Выберите папку с музыкой" "$DOCUMENTS"
  Pop $R0
  StrCmp $R0 "error" hsMusicBrowse_done
  StrCpy $MUSIC_DIR $R0
  ${NSD_SetText} $MUSIC_INPUT $MUSIC_DIR
  hsMusicBrowse_done:
FunctionEnd

Function hsMusicPageLeave
  ${NSD_GetText} $MUSIC_INPUT $MUSIC_DIR
  StrCmp $MUSIC_DIR "" 0 hsMusicLeave_dir
  MessageBox MB_OK|MB_ICONEXCLAMATION "Укажите папку с музыкой — она обязательна для сервера."
  Abort ; a page-leave Abort keeps the user on this page (a goto would loop)
  hsMusicLeave_dir:
  ; IfFileExists accepts a plain directory path (docs §4.9.4); empty folders OK.
  IfFileExists "$MUSIC_DIR" 0 hsMusicLeave_missing
  Return
  hsMusicLeave_missing:
  MessageBox MB_OK|MB_ICONEXCLAMATION "Папка не найдена:$\r$\n$MUSIC_DIR$\r$\nВыберите её кнопкой «Обзор...» или исправьте путь."
  Abort
FunctionEnd

; ---------------------------------------------------------------------------
; Admin password page
; ---------------------------------------------------------------------------
Function hsPasswordPageCreate
  !insertmacro MUI_HEADER_TEXT "Пароль администратора" "Пароль учётной записи «admin» для входа в веб-интерфейс"
  nsDialogs::Create 1018
  Pop $R0
  ${NSD_CreateLabel} 0 0 100% 24u "Пароль администратора (логин — admin) для входа в веб-интерфейс:"
  Pop $R1
  ${NSD_CreatePassword} 0 26u 100% 14u ""
  Pop $PW_INPUT
  ${NSD_SetFocus} $PW_INPUT
  nsDialogs::Show
FunctionEnd

Function hsPasswordPageLeave
  ${NSD_GetText} $PW_INPUT $ADMIN_PW
  StrLen $R1 $ADMIN_PW
  ; IntCmp jumps: equal -> err, less -> continue, more -> continue.
  ; (The old "err 0 err" sent every NON-EMPTY password to the error branch.)
  IntCmp $R1 0 hsPasswordPageLeave_err 0 0
  Return
  hsPasswordPageLeave_err:
  MessageBox MB_OK|MB_ICONEXCLAMATION "Задайте пароль администратора — без него войти в веб-интерфейс не получится."
  Abort ; stay on the page until a password is entered
FunctionEnd

; ---------------------------------------------------------------------------
; Install
; ---------------------------------------------------------------------------
Section "Homestream Server" SecMain
  SectionIn RO

  ; Safety net: /S (silent) runs skip the interactive pages and would write a
  ; config with empty answers — stop before installing a broken server.
  StrCmp $MUSIC_DIR "" 0 sec_guard_ok
  IfSilent sec_guard_abort 0
  sec_guard_abort:
  Abort
  sec_guard_ok:

  ; Files (server exe + WinSW wrapper + icon)
  SetOutPath "$INSTDIR"
  File /r "..\build\dist\HomestreamServer\*.*"
  ; version.txt next to the exe — the tray updater reads it to decide whether
  ; an upgrade is needed (registry DisplayVersion is the fallback)
  ClearErrors
  FileOpen $R1 "$INSTDIR\version.txt" w
  IfErrors +3
  FileWrite $R1 "${VERSION}"
  FileClose $R1
  ; ANSI->UTF-8 re-encoder used below (removed again by the uninstaller)
  File "hs-encode.ps1"

  ; ---- stop & remove a previous installation's service (if any) ----
  ExecWait 'net stop ${SERVICE_NAME}'
  ExecWait '"$INSTDIR\winsw.exe" uninstall'
  ; A running tray app (or a stray server process) would lock the exe being
  ; replaced — kill leftovers; the service itself is already stopped above.
  nsExec::Exec 'taskkill /F /IM ${SERVICE_NAME}.exe'
  Pop $0
  Sleep 300

  ; ---- config.json (read by the service and the tray app) ----
  ; The service runs as LocalSystem, whose %LOCALAPPDATA% points into the
  ; system profile — the config must live machine-wide (%ProgramData%).
  ; NSIS has no built-in $PROGRAMDATA variable (it would pass through as a
  ; literal), so resolve it via the shell API: CSIDL_COMMON_APPDATA = 0x0023.
  System::Call 'shell32::SHGetSpecialFolderPath(i0, t .R2, i 0x0023, i 0)'
  Pop $0
  StrCpy $PROGRAM_DATA_DIR $R2
  ${If} $PROGRAM_DATA_DIR == ""
    MessageBox MB_OK|MB_ICONEXCLAMATION "Не удалось определить каталог ProgramData. Установка невозможна."
    Abort
  ${EndIf}
  CreateDirectory "$PROGRAM_DATA_DIR\Homestream"
  ; JSON-escape the music path: backslash -> \\, quote -> \"
  StrCpy $R0 "$MUSIC_DIR"
  ${StrRep} $R0 "$R0" '\' '\\'
  ${StrRep} $R0 "$R0" '"' '\"'
  ; data dir lives next to the machine-wide config (the service writes it)
  StrCpy $R3 "$PROGRAM_DATA_DIR\Homestream\data"
  ${StrRep} $R3 "$R3" '\' '\\'
  ; JSON-escape the admin password (backslashes first, then quotes)
  StrCpy $R4 "$ADMIN_PW"
  ${StrRep} $R4 "$R4" '\' '\\'
  ${StrRep} $R4 "$R4" '"' '\"'
  ClearErrors
  FileOpen $R1 "$PROGRAM_DATA_DIR\Homestream\config.json" w
  IfErrors hsConfigFailed
  FileWrite $R1 '{$\r$\n  "music_dir": "$R0",$\r$\n  "data_dir": "$R3",$\r$\n  "host": "127.0.0.1",$\r$\n  "port": 8000,$\r$\n  "admin_user": "admin",$\r$\n  "admin_password": "$R4"$\r$\n}$\r$\n'
  FileClose $R1
  Goto hsConfigDone
  hsConfigFailed:
  MessageBox MB_OK|MB_ICONEXCLAMATION "Не удалось записать конфигурацию в %ProgramData%\Homestream."
  hsConfigDone:

  ; ---- WinSW service wrapper config ----
  ; XML-escape the install path: & -> &amp;, < -> &lt;, > -> &gt;
  StrCpy $R2 "$INSTDIR"
  ${StrRep} $R2 "$R2" "&" "&amp;"
  ${StrRep} $R2 "$R2" "<" "&lt;"
  ${StrRep} $R2 "$R2" ">" "&gt;"
  ClearErrors
  FileOpen $R1 "$INSTDIR\winsw.xml" w
  IfErrors +4 0
  FileWrite $R1 '<?xml version="1.0" encoding="UTF-8"?>$\r$\n<service>$\r$\n  <id>${SERVICE_NAME}</id>$\r$\n  <name>${SERVICE_DISPLAY}</name>$\r$\n  <description>Homestream — домашний медиасервер (HTTP-стриминг музыки).</description>$\r$\n  <executable>$R2\${SERVICE_NAME}.exe</executable>$\r$\n  <arguments>--server</arguments>$\r$\n  <startmode>Automatic</startmode>$\r$\n  <stoptimeout>20 sec</stoptimeout>$\r$\n  <onfailure action="restart" delay="10 sec"/>$\r$\n  <logpath>$R2\logs</logpath>$\r$\n  <log mode="roll"/>$\r$\n</service>$\r$\n'
  FileClose $R1

  ; ---- re-encode config.json + winsw.xml from ANSI to UTF-8 ----
  ; NSIS FileWrite always writes the system ANSI codepage, but WinSW's XML
  ; parser and the server's config reader (tray_server.py, UTF-8) need UTF-8.
  ; With the Russian <description> above (and any Cyrillic in paths/passwords)
  ; the raw bytes are invalid UTF-8: WinSW refuses to load the config and
  ; service registration dies with exit -1. The helper re-reads the files the
  ; way FileWrite wrote them (ANSI codepage) and rewrites them UTF-8 (no BOM).
  ; powershell.exe = Windows PowerShell 5.1, whose [Text.Encoding]::Default IS
  ; the ANSI codepage (in PowerShell 7 it is UTF-8 — do not switch to pwsh).
  ExecWait 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$INSTDIR\hs-encode.ps1" "$PROGRAM_DATA_DIR\Homestream\config.json" "$PROGRAM_DATA_DIR\Homestream\config.json" "$INSTDIR\winsw.xml" "$INSTDIR\winsw.xml"' $0
  IntCmp $0 0 hsReEncodeOk hsReEncodeErr hsReEncodeErr
  hsReEncodeOk:
  Goto hsReEncodeDone
  hsReEncodeErr:
  MessageBox MB_OK|MB_ICONEXCLAMATION "Не удалось перекодировать конфигурацию в UTF-8 (код $0). Установка прервана."
  Abort
  hsReEncodeDone:

  CreateDirectory "$INSTDIR\logs"
  CreateDirectory "$PROGRAM_DATA_DIR\Homestream\data"

  ; ---- register the service, grant start/stop to users, start it ----
  ExecWait '"$INSTDIR\winsw.exe" install' $0
  ; IntCmp jumps: equal -> ok, less/greater -> err. (The old "ok 0 ok" made
  ; the failure branch unreachable — a failed registration passed silently.)
  IntCmp $0 0 hsServiceOk hsServiceErr hsServiceErr
  hsServiceOk:
  ExecWait 'sc sdset ${SERVICE_NAME} "${SERVICE_SD}"'
  ExecWait 'sc config ${SERVICE_NAME} start= auto'
  ExecWait 'net start ${SERVICE_NAME}'
  Goto hsServiceDone
  hsServiceErr:
  MessageBox MB_OK|MB_ICONEXCLAMATION "Не удалось зарегистрировать службу «${SERVICE_DISPLAY}» (код $0)."
  hsServiceDone:

  ; ---- shortcuts ----
  CreateDirectory "$SMPROGRAMS\Homestream"
  CreateShortcut "$DESKTOP\Homestream.lnk" "$INSTDIR\HomestreamServer.exe" "" "$INSTDIR\icon.ico"
  CreateShortcut "$SMPROGRAMS\Homestream\Homestream Server.lnk" "$INSTDIR\HomestreamServer.exe" "" "$INSTDIR\icon.ico"

  ; ---- uninstaller + registry (64-bit view, machine-wide) ----
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  SetRegView 64
  WriteRegStr HKLM "SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\HomestreamServer" "DisplayName" "Homestream Server ${VERSION}"
  WriteRegStr HKLM "SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\HomestreamServer" "DisplayVersion" "${VERSION}"
  WriteRegStr HKLM "SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\HomestreamServer" "Publisher" "Homestream"
  WriteRegStr HKLM "SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\HomestreamServer" "InstallLocation" "$INSTDIR"
  WriteRegStr HKLM "SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\HomestreamServer" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKLM "SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\HomestreamServer" "DisplayIcon" "$INSTDIR\icon.ico"
SectionEnd

; ---------------------------------------------------------------------------
; Uninstall
; ---------------------------------------------------------------------------
Section "Uninstall"
  ExecWait 'net stop ${SERVICE_NAME}'
  ExecWait '"$INSTDIR\winsw.exe" uninstall'
  Sleep 1500

  Delete "$DESKTOP\Homestream.lnk"
  Delete "$SMPROGRAMS\Homestream\Homestream Server.lnk"
  RMDir "$SMPROGRAMS\Homestream"

  SetRegView 64
  DeleteRegKey HKLM "SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\HomestreamServer"

  ; Keep %ProgramData%\Homestream (config + database) so a reinstall keeps
  ; the library and existing users.
  RMDir /r "$INSTDIR"
SectionEnd
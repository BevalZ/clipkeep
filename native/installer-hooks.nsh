; Hooks included by Tauri's NSIS installer template.

!define AUTOSTART_TASK "\clipkeep-clipboard"
!define AUTOSTART_MARKER "autostart.pending"

; Tauri already expanded the Windows product name into the install path and registry keys.
; Use the new display name for the app list and shortcuts while retaining those upgrade keys.
!macro NSIS_HOOK_PREINSTALL
  !define /redef PRODUCTNAME "拾贴 ClipFerry"
!macroend

; Keep existing shortcuts when /UPDATE skips shortcut creation. Only touch our own links.
!macro MigrateShortcut folder
  !insertmacro IsShortcutTarget "${folder}\clipkeep.lnk" "$INSTDIR\${MAINBINARYNAME}.exe"
  Pop $0
  ${If} $0 = 1
    !insertmacro IsShortcutTarget "${folder}\${PRODUCTNAME}.lnk" "$INSTDIR\${MAINBINARYNAME}.exe"
    Pop $0
    ${If} $0 = 1
      Delete "${folder}\clipkeep.lnk"
    ${ElseIfNot} ${FileExists} "${folder}\${PRODUCTNAME}.lnk"
      Rename "${folder}\clipkeep.lnk" "${folder}\${PRODUCTNAME}.lnk"
    ${EndIf}
  ${EndIf}
!macroend

; First install on this machine: ask the app to enable autostart on its next launch. The elevated
; scheduled task cannot be created from here because a per-user installer is not elevated.
; Updates and reinstalls keep whatever the user chose. The history database is created on the
; first launch; settings.json only appears once a setting is changed, so it can't tell.
!macro NSIS_HOOK_POSTINSTALL
  !insertmacro MigrateShortcut "$SMPROGRAMS"
  !insertmacro MigrateShortcut "$DESKTOP"
  ${If} $UpdateMode <> 1
  ${AndIfNot} ${FileExists} "$APPDATA\${BUNDLEID}\clipkeep.db"
    FileOpen $0 "$INSTDIR\${AUTOSTART_MARKER}" w
    FileClose $0
  ${EndIf}
!macroend

; A real uninstall runs from a copy in %TEMP%. The reinstall page runs it in place (`_?=`) before
; installing the new version, and the user's autostart must survive that.
!macro NSIS_HOOK_PREUNINSTALL
  ${If} $UpdateMode <> 1
  ${AndIf} $EXEDIR != $INSTDIR
    nsExec::Exec 'schtasks.exe /Delete /TN "${AUTOSTART_TASK}" /F'
    Pop $0
    DeleteRegValue HKCU "Software\Microsoft\Windows\CurrentVersion\Run" "clipkeep"
  ${EndIf}
  Delete "$INSTDIR\${AUTOSTART_MARKER}"
!macroend

; WinStore – instalátor (NSIS). Sestavení: makensis /DVERSION=1.3.0 packaging\windows\installer.nsi
Unicode true
!define APPNAME "WinStore"
!ifndef VERSION
  !define VERSION "1.3.0"
!endif
!define UNINST "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPNAME}"

Name "${APPNAME} ${VERSION}"
OutFile "..\..\dist\WinStore-Setup-${VERSION}.exe"
InstallDir "$PROGRAMFILES64\${APPNAME}"
InstallDirRegKey HKLM "Software\${APPNAME}" "InstallDir"
RequestExecutionLevel admin
SetCompressor /SOLID lzma

!include "MUI2.nsh"
!define MUI_ICON "..\..\data\linuxstore.ico"
!define MUI_UNICON "..\..\data\linuxstore.ico"
!define MUI_FINISHPAGE_RUN "$WINDIR\explorer.exe"
!define MUI_FINISHPAGE_RUN_PARAMETERS "$INSTDIR\WinStore.exe"
!define MUI_FINISHPAGE_RUN_TEXT "Spustit WinStore"
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Czech"

Section "WinStore"
  SetShellVarContext all
  SetOutPath "$INSTDIR"
  File /r "..\..\dist\WinStore\*.*"
  CreateShortcut "$SMPROGRAMS\WinStore.lnk" "$INSTDIR\WinStore.exe"
  CreateShortcut "$DESKTOP\WinStore.lnk" "$INSTDIR\WinStore.exe"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKLM "Software\${APPNAME}" "InstallDir" "$INSTDIR"
  WriteRegStr HKLM "${UNINST}" "DisplayName" "WinStore"
  WriteRegStr HKLM "${UNINST}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKLM "${UNINST}" "Publisher" "Marek Chromý"
  WriteRegStr HKLM "${UNINST}" "DisplayIcon" "$INSTDIR\WinStore.exe"
  WriteRegStr HKLM "${UNINST}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegDWORD HKLM "${UNINST}" "NoModify" 1
  WriteRegDWORD HKLM "${UNINST}" "NoRepair" 1
SectionEnd

Section "Uninstall"
  SetShellVarContext all
  Delete "$SMPROGRAMS\WinStore.lnk"
  Delete "$DESKTOP\WinStore.lnk"
  RMDir /r "$INSTDIR"
  DeleteRegKey HKLM "${UNINST}"
  DeleteRegKey HKLM "Software\${APPNAME}"
SectionEnd

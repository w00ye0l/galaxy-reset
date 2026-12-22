# 배포 저장 공간 자동 정리

`Publish App Update`와 `Publish Windows EXE`는 게시 작업 성공 후에만
`cleanup` 작업을 실행합니다. 새 APK 게시 또는 EXE 업로드가 실패하면 정리하지 않습니다.

- Actions: `galaxy-reset-debug-apk`, `galaxy-reset-windows-버전` 각각 최신 정상 빌드 1개 보존.
  EXE 결과물 이름은 동봉 앱 버전에서 자동 생성합니다(예: `galaxy-reset-windows-1.1.32`).
  압축 안의 실행 파일명은 끝 버전 번호만 표시합니다(예: `갤럭시 초기화 v32.exe`, 다음 버전은 `갤럭시 초기화 v33.exe`).
  이전 `galaxy-reset-v8`과 버전별 EXE 결과물은 모두 같은 종류로 묶어서 최신 1개만 남깁니다.
  진행 중인 빌드와 이번 배포 시작 이후의 다른 빌드 결과물은 건드리지 않습니다.
- Releases: `app-v숫자.숫자.숫자` 형식의 정식 릴리스 중 최신 버전 1개만 보존.
  이전 릴리스의 첨부 파일도 함께 삭제하므로 예전 버전 다운로드 링크는 사용할 수 없게 됩니다.
- 초안, 사전 릴리스, 다른 형식의 릴리스, Git 태그, Git LFS 파일은 삭제하지 않습니다.
- 최신 버전보다 오래된 버전에 EXE만 추가할 때는 릴리스를 정리하지 않습니다.
- 정리 단계가 실패해도 이미 게시된 배포 파일은 유지됩니다. Actions의 정리 작업 로그에서
  실패를 확인하고 다시 실행할 수 있습니다.

구현은 `tools/cleanup_release_storage.py`이며 기본 동작은 삭제 없는 계획 출력입니다.
워크플로에서만 `--apply`를 전달합니다. 계획 출력에도 저장소와 실행을 조회할 수 있는
`GH_TOKEN`, `GITHUB_REPOSITORY`, `GITHUB_RUN_ID`와 `--tag`가 필요합니다.

검증: `python3 -m unittest -v test_release_storage_cleanup`

이 설정은 변경된 워크플로가 GitHub에 반영된 이후의 배포부터 적용됩니다.

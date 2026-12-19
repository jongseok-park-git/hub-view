# hub-view

업무 통합 런처의 보기 전용 페이지입니다. 메뉴 화면은 메뉴마다 AES-256-GCM 으로 잠겨 있어, 받은 링크(열쇠)나 비밀번호가 있어야 열립니다.
이 저장소에는 잠긴 파일을 만드는 틀만 있고, 내용은 없습니다.

- 처음 한 번 받은 링크로 열면 그 기기·브라우저에서는 다음부터 주소만으로 바로 열립니다.
- 20분마다 원본 자료가 바뀌었는지 보고, 바뀌었으면 다시 만들어 올립니다(Actions → 보기 페이지 만들기).
- 메뉴와 권한은 업무 런처 권한 관리를 그대로 따릅니다(관리자 전용·PC 프로그램 메뉴는 빠짐).

## 관리

- 비밀값(Settings → Secrets and variables → Actions): `SITE_PASSWORD`, `VIEWER_EMAIL`, `EXCLUDE_MENUS`(선택, 쉼표), `DATA_REPO`, `CODE_REPO`, `DATA_DEPLOY_KEY`, `CODE_DEPLOY_KEY`
- 비밀번호 바꾸기: `SITE_PASSWORD` 를 바꾼 뒤 Actions → 보기 페이지 만들기 → Run workflow. 예전 링크는 바로 막히고, 새 링크를 다시 보내야 합니다.
- 보는 사람 바꾸기: `VIEWER_EMAIL` 을 바꾼 뒤 Run workflow.

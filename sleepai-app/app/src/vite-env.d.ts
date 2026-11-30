/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** 보드 호스트 이름 후보(쉼표로 구분). `<이름>.local:8000`으로 찾는다 */
  readonly VITE_BOARD_HOSTS?: string;
}

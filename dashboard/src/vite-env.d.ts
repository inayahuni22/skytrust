/// <reference types="vite/client" />

// Build-time settings (see .env.example).
interface ImportMetaEnv {
  readonly VITE_DATA_SOURCE?: "static" | "api";
  readonly VITE_API_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}

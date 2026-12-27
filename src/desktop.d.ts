interface DesktopTrainingFile {
  name: string;
  path: string;
  size: number;
  mimeType: string;
  content: string;
}

interface DesktopExportResult {
  canceled: boolean;
  path?: string;
}

interface DesktopEngineeringResponse {
  ok: boolean;
  result?: Record<string, unknown>;
  error?: string;
}

interface DesktopApi {
  isDesktop: boolean;
  platform: string;
  versions: {
    chrome: string;
    electron: string;
    node: string;
  };
  pickTrainingFiles: () => Promise<DesktopTrainingFile[]>;
  exportKnowledgeBase: (
    data: string,
    suggestedName: string
  ) => Promise<DesktopExportResult>;
  // Controlled channel to the Python deterministic core (szm_ai).
  // Interface contract: docs/DESKTOP_INTEGRATION_INTERFACE.md
  askEngineering?: (question: string) => Promise<DesktopEngineeringResponse>;
}

declare global {
  interface Window {
    desktop?: DesktopApi;
  }
}

export {};

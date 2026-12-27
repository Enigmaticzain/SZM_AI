// Client for the deterministic Python engineering core (szm_ai).
//
// Transport, in order:
// 1. Electron IPC  window.desktop.askEngineering  (main.cjs "engineering:ask")
// 2. Vite dev proxy "/api/engineering/ask"        (szm_ai/desktop_bridge.py)
// Relative URL only — browser code never calls a hard-coded localhost port.
//
// If neither transport is available the core is reported unavailable. This
// module NEVER falls back to a language-model answer dressed up as a
// verified engineering result.

export interface EngineeringCalculation {
  name: string;
  formula: string;
  result: number;
  unit: string;
  answer: string;
  inputs: Record<string, number | string>;
  assumptions: string[];
}

export interface EngineeringResult {
  part: string;
  final: string | null;
  explanation: string;
  warnings: string[];
  confidence: number;
  confidence_semantics: string;
  verification_status: string;
  model_participated: boolean;
  missing_inputs: string[];
  applicability: string[];
  calculations: EngineeringCalculation[];
  evidence: Array<{ source: string; text: string; score: number }>;
}

export interface EngineeringAskOutcome {
  available: boolean;
  result?: EngineeringResult;
  error?: string;
}

const MAX_QUESTION_LENGTH = 2000;

export async function askEngineeringCore(question: string): Promise<EngineeringAskOutcome> {
  const trimmed = question.trim();
  if (!trimmed) {
    return { available: false, error: 'Empty question' };
  }
  if (trimmed.length > MAX_QUESTION_LENGTH) {
    return { available: false, error: `Question exceeds ${MAX_QUESTION_LENGTH} characters` };
  }

  // 1) Electron IPC (primary desktop path).
  const desktopAsk = window.desktop?.askEngineering;
  if (typeof desktopAsk === 'function') {
    try {
      const response = await desktopAsk(trimmed);
      if (response?.ok && response.result) {
        return { available: true, result: response.result as unknown as EngineeringResult };
      }
      return { available: false, error: response?.error || 'Engineering core returned an error' };
    } catch (error) {
      return {
        available: false,
        error: error instanceof Error ? error.message : 'Engineering core IPC failed',
      };
    }
  }

  // 2) Dev/preview server proxy (relative URL; Vite forwards server-side
  //    to the Python bridge). In a plain static build this 404s/throws and
  //    the core is simply reported unavailable.
  try {
    const response = await fetch('/api/engineering/ask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question: trimmed }),
    });
    if (!response.ok) {
      return { available: false, error: `Engineering bridge HTTP ${response.status}` };
    }
    const payload = (await response.json()) as {
      ok?: boolean;
      result?: EngineeringResult;
      error?: string;
    };
    if (payload.ok && payload.result) {
      return { available: true, result: payload.result };
    }
    return { available: false, error: payload.error || 'Engineering bridge error' };
  } catch (error) {
    return {
      available: false,
      error: error instanceof Error ? error.message : 'Engineering bridge unreachable',
    };
  }
}

export function isDeterministicResult(result: EngineeringResult): boolean {
  return result.verification_status.startsWith('deterministic-');
}

export function formatEngineeringResult(result: EngineeringResult): string {
  const lines: string[] = [];
  lines.push(
    `FINAL: ${result.final ?? '(no final value — see notes)'}`,
  );
  if (result.explanation) {
    lines.push(result.explanation);
  }
  for (const calc of result.calculations) {
    const inputs = Object.entries(calc.inputs)
      .map(([key, value]) => `${key}=${value}`)
      .join(', ');
    lines.push(`Calculation (${calc.name}): ${calc.formula}; inputs: ${inputs}; result: ${calc.answer}`);
    if (calc.assumptions.length > 0) {
      lines.push(`Assumptions: ${calc.assumptions.join('; ')}`);
    }
  }
  for (const item of result.evidence) {
    lines.push(`Source [${item.source}]: ${item.text}`);
  }
  if (result.missing_inputs.length > 0) {
    lines.push(`Missing inputs: ${result.missing_inputs.join(', ')}`);
  }
  for (const warning of result.warnings) {
    lines.push(`Note: ${warning}`);
  }
  lines.push(
    `Handled by: ${result.part} | verification: ${result.verification_status || 'unspecified'} | ` +
      `language model: ${result.model_participated ? 'yes (unverified)' : 'no'}`,
  );
  return lines.join('\n');
}

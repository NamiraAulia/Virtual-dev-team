export interface ModelOption {
  id: string;
  name: string;
  quotaTag: string;
}

export const AVAILABLE_MODELS: ModelOption[] = [
  { id: "deepseek-v4.1-flash", name: "DeepSeek v4.1 Flash", quotaTag: "FreePI Fast" },
  { id: "gemini-flash-latest", name: "Gemini Flash", quotaTag: "Fast & Reliable" },
  { id: "gemini-flash-lite-latest", name: "Gemini Flash Lite", quotaTag: "Low Latency" },
  { id: "gemini-2.5-flash", name: "Gemini 2.5 Flash", quotaTag: "Balanced" },
  { id: "gemini-3.5-flash", name: "Gemini 3.5 Flash", quotaTag: "High Reasoning" },
  { id: "gemini-4-hydrogen", name: "Gemini 4 Hydrogen", quotaTag: "Next-Gen" },
  { id: "nvidia/nemotron-3.5-lightning:free", name: "Nemotron 3.5", quotaTag: "OpenRouter Free" },
  { id: "cohere/north-mini-code:free", name: "Cohere Code", quotaTag: "OpenRouter Free" },
];

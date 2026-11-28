/**
 * LLMService — Routes AI chat through the ORBITAL backend proxy.
 * 
 * The API key is kept server-side (never exposed to the browser).
 * Backend proxies to Groq API (OpenAI-compatible, ultra-fast inference).
 */

import { apiFetch } from './api.js';

const GEOINT_SYSTEM_PROMPT = "Answer general Earth observation questions concisely. You receive map coordinates and a year only. Describe specific observations only when supplied with measurements. Direct requests for measurements to the analysis tools.";

/**
 * Stream a response via the backend Groq proxy.
 * @param {string} userQuery - The user's question
 * @param {object} context - { location: { lat, lon, name, cameraAlt }, selectedYear }
 * @param {function} onToken - Callback fired for each streamed token chunk
 * @param {function} onDone - Callback fired when streaming completes
 * @param {function} onError - Callback fired on error
 */
export async function streamMistralResponse(userQuery, context, onToken, onDone, onError) {
  const { location, selectedYear } = context;
  const lat = location?.lat?.toFixed(4) || '0';
  const lon = location?.lon?.toFixed(4) || '0';
  const alt = Math.round(location?.cameraAlt || 0);
  const locName = location?.name || 'Unknown';

  const contextMessage = `[LIVE TELEMETRY]
- Target: ${locName} (${lat}°N, ${lon}°E)
- Camera Altitude: ${alt}m ${alt > 1000000 ? '(Continental scale)' : alt > 100000 ? '(Regional scale)' : alt > 10000 ? '(City scale)' : alt > 1000 ? '(Neighborhood scale)' : '(Street level)'}
- Timeline Year: ${selectedYear}

[USER QUERY]
${userQuery}`;

  try {
    // Route through backend proxy (keeps API key server-side)
    const response = await apiFetch("/api/ai/chat", {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        messages: [
          { role: 'system', content: GEOINT_SYSTEM_PROMPT },
          { role: 'user', content: contextMessage },
        ],
        temperature: 0.4,
        max_tokens: 1024,
        stream: false, // Groq is so fast we don't need streaming
      }),
    });

    if (!response.ok) {
      const errBody = await response.text();
      throw new Error(`Backend AI proxy error (${response.status}): ${errBody}`);
    }

    const data = await response.json();
    const fullText = data.choices?.[0]?.message?.content || 'No response generated.';
    
    onDone(fullText, data.model);
  } catch (err) {
    onError(err);
  }
}

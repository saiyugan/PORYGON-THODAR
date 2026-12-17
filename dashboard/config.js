/*
 * K! Hacks Dashboard - runtime endpoint configuration.
 *
 * Everything in this file is PUBLIC: it is shipped to every browser that opens
 * the dashboard (locally or on Vercel). Never put passwords, tokens or API keys here.
 *
 * Both endpoints are addresses on the computer that runs the BROWSER.
 * "127.0.0.1" always means "this computer", even when the page itself was
 * loaded from Vercel. Opening the Vercel URL on a teammate's laptop connects to
 * that teammate's own Engine/Nemotron, never to yours.
 *
 * You can override either value for one visit by adding to the page address:
 *     ?ws=ws://127.0.0.1:9000           (Engine WebSocket)
 *     ?ai=http://127.0.0.1:8081         (local Nemotron llama-server)
 * A future remote Engine would need a secure wss:// address here; none exists yet.
 */
window.KHACKS_CONFIG = {
  // Engine v0.3 (engine/server.py) default.
  engineUrl: "ws://127.0.0.1:8765",
  // llama-server started by C:\AI\Start_Nemotron.bat (Nemotron 3 Nano 4B).
  nemotronUrl: "http://127.0.0.1:8080",
};

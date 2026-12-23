let socket;
async function connect() {
  const id = document.querySelector('#match').value.trim();
  if (!id) return;
  const response = await fetch(`/api/v1/matches/${id}/scorecard`);
  const scores = await response.json();
  if (scores[0]) render(scores[0]);
  socket = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/matches/${id}`);
  socket.onopen = () => document.querySelector('#status').textContent = 'Connected';
  socket.onclose = () => document.querySelector('#status').textContent = 'Disconnected';
  socket.onmessage = event => render(JSON.parse(event.data));
}
function render(score) { document.querySelector('#score').textContent = `${score.runs}/${score.wickets} (${score.overs})`; document.querySelector('#detail').textContent = `Sequence ${score.last_sequence} · ${score.integrity} · updated ${new Date().toLocaleTimeString()}`; }
async function simulate(action) { const id = document.querySelector('#match').value.trim(); if (!id) return; const response = await fetch(`/api/v1/matches/${id}/simulation/${action}`, {method:'POST'}); const result = await response.json(); document.querySelector('#status').textContent = result.status || 'simulation error'; }

/* Tabuleiro animado: toca os lances que o servidor preparou (web/replay.py). Sem bibliotecas. */
(() => {
  "use strict";
  const root = document.querySelector("[data-replay]");
  const dataEl = document.getElementById("replay-data");
  if (!root || !dataEl) return;

  const data = JSON.parse(dataEl.textContent);
  const plies = data.plies;
  const sprite = root.dataset.pieces;
  const baseClock = root.dataset.base ? Number(root.dataset.base) : null;
  const svg = root.querySelector(".board svg");
  const movesEl = root.querySelector(".moves");
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const NS = "http://www.w3.org/2000/svg";
  const XLINK = "http://www.w3.org/1999/xlink";
  const FILES = "abcdefgh";
  const SQ = 100;

  let index = 0; // quantos lances já foram jogados
  let flipped = false;
  let timer = null;
  let speed = 1;
  let pieceLayer = null;
  let highlightLayer = null;
  const pieces = new Map(); // casa -> elemento <g> da peça

  const make = (tag, attrs, parent) => {
    const node = document.createElementNS(NS, tag);
    for (const [key, value] of Object.entries(attrs || {})) node.setAttribute(key, value);
    if (parent) parent.appendChild(node);
    return node;
  };

  const position = (square) => {
    const file = FILES.indexOf(square[0]);
    const rank = Number(square[1]) - 1;
    return [(flipped ? 7 - file : file) * SQ, (flipped ? rank : 7 - rank) * SQ];
  };
  const translate = (square) => {
    const [x, y] = position(square);
    return `translate(${x}px, ${y}px)`;
  };

  const isLight = (file, rankIndex) => (file + rankIndex) % 2 === 1;

  const parseFen = (placement) => {
    const map = {};
    placement.split("/").forEach((row, r) => {
      let file = 0;
      for (const ch of row) {
        if (/\d/.test(ch)) file += Number(ch);
        else {
          map[FILES[file] + (8 - r)] = (ch === ch.toUpperCase() ? "w" : "b") + ch.toUpperCase();
          file += 1;
        }
      }
    });
    return map;
  };

  const setSprite = (group, code) => {
    const use = group.firstChild;
    use.setAttribute("href", `${sprite}#${code}`);
    use.setAttributeNS(XLINK, "href", `${sprite}#${code}`);
  };

  const addPiece = (square, code) => {
    const group = make("g", { class: "piece" }, pieceLayer);
    group.style.transform = translate(square);
    make("use", { width: SQ, height: SQ }, group);
    setSprite(group, code);
    pieces.set(square, group);
    return group;
  };

  const drawBoard = () => {
    svg.replaceChildren();
    const squares = make("g", {}, svg);
    for (let file = 0; file < 8; file += 1) {
      for (let rank = 0; rank < 8; rank += 1) {
        const [x, y] = position(FILES[file] + (rank + 1));
        make("rect", { x, y, width: SQ, height: SQ, class: (file + rank) % 2 ? "sq-l" : "sq-d" }, squares);
      }
    }
    highlightLayer = make("g", {}, svg);
    const coords = make("g", { "aria-hidden": "true" }, svg);
    for (let col = 0; col < 8; col += 1) {
      const file = flipped ? 7 - col : col;
      const label = isLight(file, flipped ? 7 : 0) ? "co-d" : "co-l"; // a letra contrasta com a casa por baixo
      const text = make("text", { x: col * SQ + 92, y: 790, "text-anchor": "end", class: label }, coords);
      text.textContent = FILES[file];
    }
    for (let row = 0; row < 8; row += 1) {
      const rank = flipped ? row + 1 : 8 - row;
      const label = isLight(flipped ? 7 : 0, rank - 1) ? "co-d" : "co-l";
      const text = make("text", { x: 8, y: row * SQ + 22, class: label }, coords);
      text.textContent = rank;
    }
    pieceLayer = make("g", {}, svg);
  };

  const formatClock = (seconds) => {
    if (seconds === null || seconds === undefined) return "";
    if (seconds < 60) return seconds.toFixed(1);
    const whole = Math.floor(seconds);
    const h = Math.floor(whole / 3600);
    const m = Math.floor((whole % 3600) / 60);
    const s = String(whole % 60).padStart(2, "0");
    return h ? `${h}:${String(m).padStart(2, "0")}:${s}` : `${m}:${s}`;
  };

  const clockOf = (color) => {
    for (let i = index - 1; i >= 0; i -= 1) {
      if (plies[i].color === color && plies[i].clock !== null) return plies[i].clock;
    }
    return baseClock;
  };

  const updateUi = () => {
    highlightLayer.replaceChildren();
    if (index > 0) {
      for (const square of [plies[index - 1].from, plies[index - 1].to]) {
        const [x, y] = position(square);
        make("rect", { x, y, width: SQ, height: SQ, class: "hl" }, highlightLayer);
      }
    }
    for (const button of movesEl.querySelectorAll("button")) {
      const current = Number(button.dataset.ply) === index;
      if (current) {
        button.setAttribute("aria-current", "true");
        button.scrollIntoView({ block: "nearest" });
      } else {
        button.removeAttribute("aria-current");
      }
    }
    for (const color of ["w", "b"]) {
      root.querySelector(`[data-clock="${color}"]`).textContent = formatClock(clockOf(color));
    }
    const at = (act) => root.querySelector(`[data-act="${act}"]`);
    at("first").disabled = at("prev").disabled = index === 0;
    at("next").disabled = at("last").disabled = index === plies.length;
    at("play").setAttribute("aria-pressed", timer ? "true" : "false");
    at("play").setAttribute("aria-label", timer ? "Pausa" : "Reproduzir");
    root.querySelector(".counter").textContent = `${index} / ${plies.length}`;
  };

  /* Mostra a posição depois de `i` lances, sem animação (ou, ao recuar, com a peça a voltar). */
  const render = (i, back) => {
    index = i;
    pieceLayer.replaceChildren();
    pieces.clear();
    const map = parseFen(i === 0 ? data.start : plies[i - 1].fen);
    for (const [square, code] of Object.entries(map)) addPiece(square, code);
    updateUi();
    if (back && !reduced) {
      const group = pieces.get(back.from);
      if (group) {
        group.style.transition = "none";
        group.style.transform = translate(back.to);
        void group.getBoundingClientRect();
        group.style.transition = "";
        group.style.transform = translate(back.from);
      }
    }
  };

  const forward = () => {
    if (index >= plies.length) return false;
    const ply = plies[index];
    const mover = pieces.get(ply.from);
    if (!mover) {
      render(index + 1);
      return true;
    }
    if (ply.captured) {
      const dead = pieces.get(ply.captured);
      pieces.delete(ply.captured);
      if (dead) {
        pieceLayer.insertBefore(dead, pieceLayer.firstChild); // fica por baixo de quem captura
        dead.classList.add("captured");
        setTimeout(() => dead.remove(), reduced ? 0 : 280);
      }
    }
    pieces.delete(ply.from);
    mover.style.transform = translate(ply.to);
    pieces.set(ply.to, mover);
    if (ply.rook) {
      const rook = pieces.get(ply.rook[0]);
      if (rook) {
        pieces.delete(ply.rook[0]);
        rook.style.transform = translate(ply.rook[1]);
        pieces.set(ply.rook[1], rook);
      }
    }
    if (ply.promotion) setSprite(mover, ply.color + ply.promotion);
    index += 1;
    updateUi();
    return true;
  };

  const backward = () => {
    if (index === 0) return false;
    const ply = plies[index - 1];
    render(index - 1, { from: ply.from, to: ply.to });
    return true;
  };

  const pause = () => {
    clearInterval(timer);
    timer = null;
    updateUi();
  };
  const play = () => {
    if (timer) return;
    if (index >= plies.length) render(0);
    timer = setInterval(() => {
      if (!forward() || index >= plies.length) pause();
    }, 900 / speed);
    updateUi();
  };
  const restartTimer = () => {
    if (!timer) return;
    clearInterval(timer);
    timer = null;
    play();
  };
  const flip = () => {
    flipped = !flipped;
    root.classList.toggle("flipped", flipped);
    drawBoard();
    render(index);
  };

  const actions = {
    first: () => render(0),
    prev: () => backward(),
    next: () => forward(),
    last: () => render(plies.length),
    play: () => (timer ? pause() : play()),
    flip,
  };

  root.addEventListener("click", (event) => {
    const move = event.target.closest("[data-ply]");
    if (move) return render(Number(move.dataset.ply));
    const button = event.target.closest("[data-act]");
    if (button && actions[button.dataset.act]) {
      if (button.dataset.act !== "play") pause();
      actions[button.dataset.act]();
    }
  });
  root.querySelector("[data-speed]").addEventListener("change", (event) => {
    speed = Number(event.target.value);
    restartTimer();
  });
  document.addEventListener("keydown", (event) => {
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    if (event.target.closest("input, select, textarea")) return;
    if (event.target.closest("button") && (event.key === " " || event.key === "Enter")) return;
    const keys = {
      ArrowRight: () => { pause(); forward(); },
      ArrowLeft: () => { pause(); backward(); },
      Home: () => { pause(); render(0); },
      End: () => { pause(); render(plies.length); },
      " ": () => actions.play(),
      f: flip,
      F: flip,
    };
    if (keys[event.key]) {
      event.preventDefault();
      keys[event.key]();
    }
  });

  drawBoard();
  const requested = Number(new URLSearchParams(location.search).get("ply"));
  render(Number.isInteger(requested) && requested > 0 ? Math.min(requested, plies.length) : 0);
})();

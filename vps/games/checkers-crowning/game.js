(() => {
  'use strict';

  const release = '20260725-game-runtime-3';
  const boardEl = document.getElementById('board');
  const statusEl = document.getElementById('status');
  const turnEl = document.getElementById('turn-label');
  const moveEl = document.getElementById('move-count');
  const crownEl = document.getElementById('crown-count');

  const diagnostics = {
    release,
    ready: false,
    currentPlayer: 'red',
    selected: null,
    moveCount: 0,
    crownedCount: 0,
    lastMove: null,
    lastInput: null,
    boardSignature: '',
  };

  let board = [];
  let currentPlayer = 'red';
  let selected = null;
  let legalTargets = [];
  let moveCount = 0;
  let crownedCount = 0;

  function emptyBoard() {
    return Array.from({ length: 8 }, () => Array.from({ length: 8 }, () => null));
  }

  function updateDiagnostics() {
    diagnostics.ready = true;
    diagnostics.currentPlayer = currentPlayer;
    diagnostics.selected = selected ? { row: selected.row, col: selected.col } : null;
    diagnostics.moveCount = moveCount;
    diagnostics.crownedCount = crownedCount;
    diagnostics.boardSignature = board
      .map((row) => row.map((piece) => {
        if (!piece) return '.';
        return piece.color[0] + (piece.king ? 'K' : 'M');
      }).join(''))
      .join('/');
    document.body.dataset.gameReady = String(diagnostics.ready);
    document.body.dataset.currentPlayer = diagnostics.currentPlayer;
    document.body.dataset.moveCount = String(diagnostics.moveCount);
    document.body.dataset.crownedCount = String(diagnostics.crownedCount);
    document.body.dataset.lastInput = diagnostics.lastInput || '';
    document.body.dataset.lastMove = diagnostics.lastMove
      ? `${diagnostics.lastMove.from.row},${diagnostics.lastMove.from.col}->${diagnostics.lastMove.to.row},${diagnostics.lastMove.to.col}`
      : '';
    window.__checkersCrowningDiagnostics = diagnostics;
  }

  function setStatus(message) {
    statusEl.textContent = message;
    turnEl.textContent = currentPlayer === 'red' ? 'Red' : 'Blue';
    moveEl.textContent = String(moveCount);
    crownEl.textContent = String(crownedCount);
    updateDiagnostics();
  }

  function seedNormalGame() {
    board = emptyBoard();
    for (let row = 0; row < 3; row += 1) {
      for (let col = 0; col < 8; col += 1) {
        if ((row + col) % 2 === 1) board[row][col] = { color: 'black', king: false };
      }
    }
    for (let row = 5; row < 8; row += 1) {
      for (let col = 0; col < 8; col += 1) {
        if ((row + col) % 2 === 1) board[row][col] = { color: 'red', king: false };
      }
    }
    currentPlayer = 'red';
    selected = null;
    legalTargets = [];
    moveCount = 0;
    crownedCount = 0;
    diagnostics.lastMove = null;
    diagnostics.lastInput = 'new-game';
    render();
    setStatus('Red to move.');
  }

  function seedCrownProof() {
    board = emptyBoard();
    board[1][2] = { color: 'red', king: false };
    board[6][5] = { color: 'black', king: false };
    currentPlayer = 'red';
    selected = null;
    legalTargets = [];
    moveCount = 0;
    crownedCount = 0;
    diagnostics.lastMove = null;
    diagnostics.lastInput = 'crown-proof-setup';
    render();
    setStatus('Crown proof ready: move the red piece to the top row.');
  }

  function directionsFor(piece) {
    if (piece.king) return [[-1, -1], [-1, 1], [1, -1], [1, 1]];
    return piece.color === 'red' ? [[-1, -1], [-1, 1]] : [[1, -1], [1, 1]];
  }

  function inBounds(row, col) {
    return row >= 0 && row < 8 && col >= 0 && col < 8;
  }

  function movesFor(row, col) {
    const piece = board[row][col];
    if (!piece) return [];

    const moves = [];
    for (const [rowStep, colStep] of directionsFor(piece)) {
      const nextRow = row + rowStep;
      const nextCol = col + colStep;
      if (!inBounds(nextRow, nextCol)) continue;
      if (!board[nextRow][nextCol]) {
        moves.push({ row: nextRow, col: nextCol, jump: false });
        continue;
      }

      const jumpRow = row + rowStep * 2;
      const jumpCol = col + colStep * 2;
      const target = board[nextRow][nextCol];
      if (
        target
        && target.color !== piece.color
        && inBounds(jumpRow, jumpCol)
        && !board[jumpRow][jumpCol]
      ) {
        moves.push({ row: jumpRow, col: jumpCol, jump: true, captureRow: nextRow, captureCol: nextCol });
      }
    }
    return moves;
  }

  function isLegalTarget(row, col) {
    return legalTargets.find((target) => target.row === row && target.col === col);
  }

  function selectPiece(row, col) {
    const piece = board[row][col];
    if (!piece || piece.color !== currentPlayer) {
      selected = null;
      legalTargets = [];
      diagnostics.lastInput = `ignored-${row}-${col}`;
      render();
      setStatus(`${currentPlayer === 'red' ? 'Red' : 'Blue'} to move.`);
      return;
    }

    selected = { row, col };
    legalTargets = movesFor(row, col);
    diagnostics.lastInput = `select-${row}-${col}`;
    render();
    setStatus(legalTargets.length ? 'Choose a highlighted destination.' : 'That piece has no legal move.');
  }

  function moveSelected(row, col, target) {
    const from = selected;
    const piece = board[from.row][from.col];
    board[from.row][from.col] = null;
    board[row][col] = piece;
    if (target.jump) board[target.captureRow][target.captureCol] = null;

    let crowned = false;
    if (!piece.king && ((piece.color === 'red' && row === 0) || (piece.color === 'black' && row === 7))) {
      piece.king = true;
      crowned = true;
      crownedCount += 1;
    }

    moveCount += 1;
    diagnostics.lastInput = `move-${from.row}-${from.col}-to-${row}-${col}`;
    diagnostics.lastMove = {
      from,
      to: { row, col },
      color: piece.color,
      jump: !!target.jump,
      crowned,
    };

    selected = null;
    legalTargets = [];
    currentPlayer = currentPlayer === 'red' ? 'black' : 'red';
    render();
    setStatus(crowned ? 'Crowned! The piece is now a king.' : `${currentPlayer === 'red' ? 'Red' : 'Blue'} to move.`);
  }

  function handleSquare(row, col) {
    const target = selected ? isLegalTarget(row, col) : null;
    if (selected && target) {
      moveSelected(row, col, target);
      return;
    }
    selectPiece(row, col);
  }

  function squareLabel(row, col, piece, legal, isSelected) {
    if (piece) {
      const crown = piece.king ? ' king' : '';
      return `${piece.color}${crown} piece at row ${row + 1}, column ${col + 1}`;
    }
    if (legal) return `legal destination row ${row + 1}, column ${col + 1}`;
    if (isSelected) return `selected square row ${row + 1}, column ${col + 1}`;
    return `empty square row ${row + 1}, column ${col + 1}`;
  }

  function render() {
    boardEl.innerHTML = '';
    for (let row = 0; row < 8; row += 1) {
      for (let col = 0; col < 8; col += 1) {
        const piece = board[row][col];
        const isDark = (row + col) % 2 === 1;
        const isSelected = selected && selected.row === row && selected.col === col;
        const legal = !!isLegalTarget(row, col);
        const square = document.createElement('button');
        square.type = 'button';
        square.className = `square ${isDark ? 'dark' : 'light'}${isSelected ? ' selected' : ''}${legal ? ' legal' : ''}`;
        square.dataset.row = String(row);
        square.dataset.col = String(col);
        square.setAttribute('role', 'gridcell');
        square.setAttribute('aria-label', squareLabel(row, col, piece, legal, isSelected));
        square.addEventListener('click', () => handleSquare(row, col));

        if (piece) {
          const token = document.createElement('span');
          token.className = `piece ${piece.color}${piece.king ? ' king' : ''}`;
          token.textContent = piece.king ? '♛' : '●';
          square.appendChild(token);
        }
        boardEl.appendChild(square);
      }
    }
    updateDiagnostics();
  }

  document.getElementById('reset-game').addEventListener('click', seedNormalGame);
  document.getElementById('crown-proof').addEventListener('click', seedCrownProof);

  window.__checkersCrowningControls = {
    seedNormalGame,
    seedCrownProof,
    diagnostics: () => ({ ...diagnostics }),
  };

  if (new URLSearchParams(window.location.search).get('e2e') === 'crown') {
    seedCrownProof();
  } else {
    seedNormalGame();
  }
})();

// @ts-check
/* The message banner at the top of a dashboard page (`#banner`). */

import {el} from './dom.js';

const banner = () => /** @type {HTMLElement} */ (document.getElementById('banner'));

/**
 * Show `message`, styled by `kind` ('error', 'success' or none), with an
 * optional `action` button and a close button.
 * @param {string} message
 * @param {string} [kind]
 * @param {{label: string, run: () => void}} [action]
 */
export function showBanner(message, kind, action) {
  const box = banner();
  box.replaceChildren(el('span', {}, message));
  box.className = 'banner' + (kind ? ' ' + kind : '');
  if (action) box.append(el('button', {class: 'btn btn-text', type: 'button', onclick: action.run}, action.label));
  box.append(el('button', {class: 'btn btn-text btn-icon', type: 'button', title: 'Close', onclick: hideBanner}, '✕'));
  box.hidden = false;
}

export function hideBanner() {
  banner().hidden = true;
}

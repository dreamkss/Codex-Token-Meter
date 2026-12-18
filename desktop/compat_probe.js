// Fixed, read-only probe. Only feature states leave the isolated world.
(async () => {
  const root = document.documentElement;
  const visible = node => !!node?.getClientRects().length && node.offsetWidth > 0 &&
    node.offsetHeight > 0 && getComputedStyle(node).visibility === 'visible' &&
    Number(getComputedStyle(node).opacity) > 0;
  const shells = [...document.querySelectorAll('main[data-app-shell-main-surface]')];
  const shell = shells.find(el => el.offsetWidth && el.offsetHeight);
  const side = [...document.querySelectorAll('aside.app-shell-left-panel')].find(visible);
  const layers = document.querySelectorAll('#dream-skin-dragon-motion');
  if (!shell && !side && !root.dataset.dreamSkin && !layers.length) return null;
  if (document.hidden || document.readyState !== 'complete' ||
      document.querySelector('dialog[open],[aria-modal="true"]')) return {window:'waiting'};
  if (shell && side && !root.hasAttribute('data-dream-skin') && !layers.length &&
      side.querySelector('.gap-nav-row-gap > button') &&
      !document.getElementById('local-codex-meter-page')) return {window:'unskinned'};
  if (!shell || !root.dataset.dreamSkin) return {window:'layout-changed'};
  if (!root.matches('[data-dream-skin="active"][data-dream-appearance~="wallpaper"]') ||
      (root.dataset.dreamTaskMode === 'off' && !document.querySelector('[data-ds-part="home"]')))
    return {window:'inactive'};
  const layer = layers[0], video = layer?.shadowRoot?.querySelector('video');
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const start = video?.currentTime;
  if (video && !reduce) await new Promise(resolve => setTimeout(resolve, 550));
  if (document.hidden || !shell.isConnected || !root.dataset.dreamSkin ||
      (layer && !layer.isConnected)) return {window:'waiting'};
  let wallpaper = 'ok';
  if (layers.length > 1 || (visible(layer) && getComputedStyle(layer).pointerEvents !== 'none'))
    wallpaper = 'unsafe-layer';
  else if (reduce) wallpaper = 'reduced';
  else if (!layer) wallpaper = 'static';
  else if (!video || !visible(layer) || video.error || video.paused ||
           video.readyState < 2 || video.currentTime === start) wallpaper = 'stalled';

  const entries = document.querySelectorAll('#local-codex-meter');
  const page = document.getElementById('local-codex-meter-page');
  const menus = [...(side?.querySelectorAll('.gap-nav-row-gap') ?? [])];
  const hasButtons = el => visible(el) && el.querySelector(':scope > button:not(#local-codex-meter)');
  let navigation = 'ok';
  if (entries.length > 1 || (page && (!visible(page) || !shell.inert)))
    navigation = 'broken';
  else if (!visible(side) || side.getBoundingClientRect().right <= 0) navigation = 'collapsed';
  else if (!menus.some(hasButtons)) navigation = 'layout-changed';
  else if (!entries.length) navigation = 'missing';
  else if (!visible(entries[0]) || !entries[0].matches('aside.app-shell-left-panel .gap-nav-row-gap > button'))
    navigation = 'broken';

  const dot = document.querySelector('main[data-app-shell-main-surface] .messaging-root.messaging-embedded:has(> .workspace > main.thread-pane > .messaging-root.messaging-embedded > .thread-pane)');
  const glass = el => ['transparent','rgba(0, 0, 0, 0)'].includes(getComputedStyle(el).backgroundColor);
  const panes = dot && [dot,...dot.querySelectorAll('.messaging-root.messaging-embedded,.thread-pane')].slice(0,4);
  return {
    window:'ok', wallpaper, navigation,
    meterPage: !page ? 'closed' : page.hasAttribute('data-wallpaper') ? 'ok' : 'opaque',
    dot: !panes ? 'not-loaded' : (panes.length === 4 && panes.every(glass)) ? 'ok' : 'opaque'
  };
})()

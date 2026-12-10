/* FYWATCH front-end content protection. This is a deterrent, not a security boundary. */
(function () {
  'use strict';

  if (window.FYWATCH_PROTECT_LOADED) return;
  window.FYWATCH_PROTECT_LOADED = true;

  var OWNER_HASH = '796668c680cf1b4fad5014f24239559e9b5c627dcf5e3872d798a2954a168a19';
  var OWNER_KEY = 'fy_owner_v1';
  var VISITOR_KEY = 'fy_visitor_v1';
  var root = document.documentElement;
  root.classList.add('fy-protected');

  var style = document.createElement('style');
  style.textContent = [
    'html.fy-protected,html.fy-protected body{user-select:none!important;-webkit-user-select:none!important}',
    'html.fy-protected *{-webkit-touch-callout:none!important}',
    'html.fy-protected img,html.fy-protected canvas,html.fy-protected svg{-webkit-user-drag:none!important}',
    '#fy-protect-watermark{position:fixed;inset:0;z-index:2147483000;pointer-events:none;overflow:hidden}',
    '#fy-protect-watermark span{position:absolute;transform:rotate(-18deg);transform-origin:center;white-space:nowrap;font:500 14px/1 "Microsoft YaHei","PingFang SC",sans-serif;color:rgba(31,78,121,.16)}',
    '#fy-protect-mask{position:fixed;inset:0;z-index:2147483001;display:none;align-items:center;justify-content:center;background:#f4f7fc;color:#14365e;text-align:center;font-family:"Microsoft YaHei","PingFang SC",sans-serif}',
    'html.fy-masked #fy-protect-mask{display:flex}',
    '#fy-protect-mask b{display:block;font-size:24px;font-weight:500;margin-bottom:10px}',
    '#fy-protect-mask span{display:block;font-size:13px;color:#687d94}',
    '@media print{html.fy-protected body{display:none!important}}'
  ].join('');
  (document.head || root).appendChild(style);

  function storageGet(key) {
    try { return window.localStorage.getItem(key); } catch (error) { return null; }
  }

  function storageSet(key, value) {
    try { window.localStorage.setItem(key, value); return true; } catch (error) { return false; }
  }

  function storageRemove(key) {
    try { window.localStorage.removeItem(key); } catch (error) { /* ignore */ }
  }

  function sha256(value) {
    if (!window.crypto || !window.crypto.subtle) return Promise.resolve('');
    var bytes = new TextEncoder().encode(value);
    return window.crypto.subtle.digest('SHA-256', bytes).then(function (buffer) {
      return Array.prototype.map.call(new Uint8Array(buffer), function (byte) {
        return ('00' + byte.toString(16)).slice(-2);
      }).join('');
    });
  }

  function cleanOwnerParameter() {
    try {
      var url = new URL(window.location.href);
      if (!url.searchParams.has('fy_owner')) return;
      url.searchParams.delete('fy_owner');
      window.history.replaceState({}, document.title, url.toString());
    } catch (error) { /* ignore */ }
  }

  function visitorId() {
    var id = storageGet(VISITOR_KEY);
    if (!id) {
      id = Math.random().toString(36).slice(2, 6).toUpperCase() + '-' + Math.random().toString(36).slice(2, 6).toUpperCase();
      storageSet(VISITOR_KEY, id);
    }
    return id;
  }

  function nowText() {
    var date = new Date();
    function pad(value) { return ('0' + value).slice(-2); }
    return date.getFullYear() + '-' + pad(date.getMonth() + 1) + '-' + pad(date.getDate()) + ' ' +
      pad(date.getHours()) + ':' + pad(date.getMinutes());
  }

  function whenReady(callback) {
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', callback, { once: true });
    else callback();
  }

  function startOwner() {
    root.classList.remove('fy-protected', 'fy-masked');
    root.classList.add('fy-owner');
  }

  function startProtection() {
    root.classList.remove('fy-owner');
    root.classList.add('fy-protected');

    function block(event) {
      if (event.cancelable) event.preventDefault();
      event.stopPropagation();
      return false;
    }

    function mask(show, reason) {
      if (!show) {
        root.classList.remove('fy-masked');
        return;
      }
      var reasonNode = document.getElementById('fy-protect-reason');
      if (reasonNode) reasonNode.textContent = reason || '内容已隐藏';
      root.classList.add('fy-masked');
    }

    function clearClipboard() {
      try {
        if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText('');
      } catch (error) { /* ignore */ }
    }

    document.addEventListener('contextmenu', block, true);
    document.addEventListener('copy', block, true);
    document.addEventListener('cut', block, true);
    document.addEventListener('selectstart', block, true);
    document.addEventListener('dragstart', block, true);
    document.addEventListener('beforeprint', function () { mask(true, '打印已禁用'); });

    document.addEventListener('keydown', function (event) {
      var key = (event.key || '').toLowerCase();
      var modifier = event.ctrlKey || event.metaKey;
      if (key === 'printscreen') {
        mask(true, '检测到截图操作');
        clearClipboard();
        block(event);
        return;
      }
      if (modifier && event.shiftKey && ['3', '4', '5'].indexOf(key) >= 0) {
        mask(true, '检测到截图操作');
        block(event);
        return;
      }
      if (key === 'f12' || (modifier && event.shiftKey && ['i', 'j', 'c'].indexOf(key) >= 0) ||
          (modifier && ['c', 'x', 's', 'u', 'p', 'a'].indexOf(key) >= 0)) {
        block(event);
      }
    }, true);

    document.addEventListener('keyup', function (event) {
      if ((event.key || '').toLowerCase() === 'printscreen') {
        mask(true, '检测到截图操作');
        clearClipboard();
      }
    }, true);

    document.addEventListener('click', function (event) {
      var target = event.target && event.target.closest ? event.target.closest('button,a') : null;
      if (!target) return;
      var label = (target.textContent || '') + ' ' + (target.id || '') + ' ' + (target.className || '');
      if (/导出|export|download/i.test(label)) {
        mask(true, '导出已禁用');
        block(event);
      }
    }, true);

    window.addEventListener('blur', function () { mask(true, '窗口失焦，内容已隐藏'); });
    window.addEventListener('focus', function () { window.setTimeout(function () { mask(false); }, 300); });
    document.addEventListener('visibilitychange', function () {
      mask(document.hidden, '页面离开前台，内容已隐藏');
    });
    window.print = function () { mask(true, '打印已禁用'); };

    whenReady(function () {
      var watermark = document.createElement('div');
      watermark.id = 'fy-protect-watermark';
      var spans = [];
      for (var row = 0; row < 9; row += 1) {
        for (var column = 0; column < 5; column += 1) {
          var span = document.createElement('span');
          span.style.left = (-4 + column * 24) + '%';
          span.style.top = (-4 + row * 14) + '%';
          spans.push(span);
          watermark.appendChild(span);
        }
      }
      document.body.appendChild(watermark);

      var maskNode = document.createElement('div');
      maskNode.id = 'fy-protect-mask';
      maskNode.innerHTML = '<div><b>内容已隐藏</b><span id="fy-protect-reason">检测到受限操作</span></div>';
      document.body.appendChild(maskNode);

      function refreshWatermark() {
        var text = 'FYWATCH · 访客 ' + visitorId() + ' · ' + nowText();
        spans.forEach(function (span) { span.textContent = text; });
      }
      refreshWatermark();
      window.setInterval(refreshWatermark, 60000);
    });
  }

  function initialize(isOwner) {
    if (isOwner) startOwner(); else startProtection();
  }

  var parameter = null;
  try { parameter = new URLSearchParams(window.location.search).get('fy_owner'); } catch (error) { /* ignore */ }

  if (parameter === 'off') {
    storageRemove(OWNER_KEY);
    cleanOwnerParameter();
    initialize(false);
    return;
  }

  if (parameter) {
    sha256(parameter).then(function (hash) {
      var valid = hash === OWNER_HASH;
      if (valid) storageSet(OWNER_KEY, OWNER_HASH);
      cleanOwnerParameter();
      initialize(valid);
    });
    return;
  }

  initialize(storageGet(OWNER_KEY) === OWNER_HASH);
})();

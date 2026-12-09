(function(){
  function bjt(){var d=new Date();return new Date(d.getTime()+(d.getTimezoneOffset()+480)*60000)}
  function pad(n){return String(n).padStart(2,'0')}
  function tick(){var els=document.querySelectorAll('[data-fy-clock]');if(!els.length)return;var d=bjt();var s=pad(d.getHours())+':'+pad(d.getMinutes())+':'+pad(d.getSeconds());els.forEach(function(e){e.textContent=s})}
  tick();setInterval(tick,1000);
  if(location.protocol.indexOf('http')!==0)return;
  var signature=null;
  function tradingWindow(){var d=bjt(),t=d.getHours()*60+d.getMinutes();return d.getDay()>=1&&d.getDay()<=5&&t>=555&&t<=1110}
  function check(){
    fetch(location.href,{method:'HEAD',cache:'no-store'}).then(function(r){
      var next=(r.headers.get('etag')||'')+'|'+(r.headers.get('last-modified')||'');
      if(signature&&next!==signature&&r.ok){location.reload();return}
      signature=next;
    }).catch(function(){});
  }
  setTimeout(check,20000);
  setInterval(function(){if(tradingWindow())check()},60000);
})();

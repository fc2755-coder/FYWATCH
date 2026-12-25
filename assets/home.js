(function(){
  var summary=window.FY_SUMMARY||{};
  var nationalLiveReady=false;
  function text(id,value){var e=document.getElementById(id);if(e)e.textContent=value}
  function num(v,d){return v===null||v===undefined?'—':Number(v).toFixed(d===undefined?2:d)}
  function sign(v,d){if(v===null||v===undefined)return '—';return (v>0?'+':'')+num(v,d)}
  function color(id,v){var e=document.getElementById(id);if(!e)return;e.classList.remove('fy-up','fy-down');if(typeof v==='number'&&isFinite(v))e.classList.add(v>=0?'fy-up':'fy-down')}
  function ranking(id,rows){var e=document.getElementById(id);if(!e)return;e.innerHTML=(rows||[]).map(function(x){return '<div class="rank-line"><span>'+x.name+'</span><b>'+sign(x.value,2)+'</b></div>'}).join('')||'—'}
  function scoreRanking(id,rows){var e=document.getElementById(id);if(!e)return;e.innerHTML=(rows||[]).map(function(x){return '<div class="rank-line"><span>'+x.name+'</span><b>'+num(x.value,1)+'</b></div>'}).join('')||'—'}
  function render(s){
    if(!s)return;summary=s;
    var n=s.national||{},m=s.margin||{},f=s.fund||{},u=s.unlock||{},i=s.industry||{};
    if(!nationalLiveReady)text('national-date',n.date||'—');
    text('national-daily',sign(n.daily_net,1)+' 亿');color('national-daily',n.daily_net);
    text('national-daily-label',md(n.date)+' 当日净流入');
    text('national-week',sign(n.week_net,1)+' 亿');color('national-week',n.week_net);
    if(!nationalLiveReady){
      text('national-return',sign(n.return_pct,2)+'%');color('national-return',n.return_pct);
      text('national-hs300',sign(n.hs300_return_pct,2)+'%');color('national-hs300',n.hs300_return_pct);
      text('national-star50',sign(n.star50_return_pct,2)+'%');color('national-star50',n.star50_return_pct);
      text('national-chinext',sign(n.chinext_return_pct,2)+'%');color('national-chinext',n.chinext_return_pct);
    }
    text('margin-date','推算 '+((m.estimate_at||'').slice(0,10)||'—'));
    text('margin-balance',m.balance_yi?num(m.balance_yi/10000,3)+' 万亿':'—');
    text('margin-to-290',typeof m.estimate_wb==='number'?num(290-m.estimate_wb,2)+' pp':'—');color('margin-to-290',290-m.estimate_wb);
    text('margin-to-230',typeof m.estimate_wb==='number'?num(m.estimate_wb-230,2)+' pp':'—');color('margin-to-230',m.estimate_wb-230);
    text('margin-net-buy-label',(m.net_buy_date||'最近交易日')+' 两融净买入');text('margin-net-buy',sign(m.net_buy_yi,1)+' 亿');color('margin-net-buy',m.net_buy_yi);
    text('margin-estimate-static',num(m.estimate_wb,2)+'%');
    text('margin-estimate-date',m.estimate_at||'模型推算');text('margin-model-delta',sign(m.estimate_delta,2)+' pp');color('margin-model-delta',m.estimate_delta);
    text('fund-date',f.date||'—');text('fund-current',num(f.ec_current,2)+'%');
    text('fund-active',sign(f.ec_week_active,2)+' pct');color('fund-active',f.ec_week_active);
    text('fund-cohort',num(f.cohort_ec_current,2)+'%');
    ranking('fund-buy-top3',f.active_buy_top3);ranking('fund-sell-top3',f.active_sell_top3);
    text('unlock-date',u.date||'—');text('unlock-next-name',u.next_name||'—');
    text('unlock-next-detail',u.next_amount?num(u.next_amount,1)+' 亿 · '+u.next_date+' 解禁':'下一笔解禁');
    text('unlock-dec',u.dec_total?Number(u.dec_total).toLocaleString('zh-CN',{maximumFractionDigits:0})+' 亿':'—');
    text('unlock-total',u.total?Number(u.total).toLocaleString('zh-CN',{maximumFractionDigits:0})+' 亿':'—');
    text('unlock-hk',u.hk_dec_total?Number(u.hk_dec_total).toLocaleString('zh-CN',{maximumFractionDigits:0})+' 亿港元':'—');
    text('unlock-hk-total',u.hk_total?Number(u.hk_total).toLocaleString('zh-CN',{maximumFractionDigits:0})+' 亿港元':'—');
    text('industry-date',i.date||'—');text('industry-leader',i.leader_name||'—');
    text('industry-leader-score','一级行业得分第一 · '+num(i.leader_score,1)+' 分');
    scoreRanking('industry-top5',i.recommend_top5);scoreRanking('industry-bottom5',i.avoid_top5);
    function md(v){return v?String(v).slice(5):'—'}
    function todayMD(){var d=new Date(),b=new Date(d.getTime()+(d.getTimezoneOffset()+480)*60000);return (b.getMonth()+1<10?'0':'')+(b.getMonth()+1)+'-'+(b.getDate()<10?'0':'')+b.getDate()}
    text('upd-fund',md(f.date)+' 周度');
    text('upd-industry',md(i.date)+' 周度');
    text('upd-unlock',md(u.date)+' 日度');
    text('upd-national',md(n.date)+' 日度');
    text('upd-natlive',todayMD()+' 实时');
    text('upd-marginlive',todayMD()+' 实时');
    ['national','margin','fund','unlock','industry'].forEach(function(k){text(k+'-conclusion',(s[k]||{}).conclusion||'—');});
    var fd=s.fed||{},bx=fd.boxes||[];
    text('fed-sub',fd.sub||'—');
    ['dot','taylor','diff','claims'].forEach(function(k,i){var b=bx[i];text('fed-'+k+'-note',b?(b.note||'—'):'—');});
    var fc=document.getElementById('fed-change');if(fc)fc.innerHTML=fd.change||'—';
    text('fed-date',fd.date||'—');
    text('fed-hikes',fd.hikes!=null?num(fd.hikes,1)+' 次':'—');
    ['fed-dot','fed-taylor','fed-diff','fed-claims'].forEach(function(id,i){var b=bx[i];text(id,b?(b.value+b.unit):'—');});
  }
  render(summary);
  function refreshSummary(){if(location.protocol.indexOf('http')!==0)return;fetch('data/summary.json',{cache:'no-store'}).then(function(r){return r.ok?r.json():null}).then(render).catch(function(){})}
  refreshSummary();
  setInterval(refreshSummary,60000);

  var margin=window.FY_MARGIN||null;
  var nationalLive=window.FY_NATIONAL_LIVE||null;
  function tradingNow(){var d=new Date(),b=new Date(d.getTime()+(d.getTimezoneOffset()+480)*60000),t=b.getHours()*60+b.getMinutes();return b.getDay()>=1&&b.getDay()<=5&&t>=555&&t<=910}
  function live(){
    if(!margin||location.protocol.indexOf('http')!==0)return;
    var s=document.createElement('script');s.src='https://qt.gtimg.cn/q=sh000985&r='+Math.random();
    s.onload=function(){
      try{
        var q=window.v_sh000985;if(!q)throw new Error('empty');var f=q.split('~'),price=parseFloat(f[3]),prev=parseFloat(f[4]),ts=f[30];
        var S=margin.series,M=margin.model,K=margin.kpi,n=S.dates.length,base=S.wb[n-1],lastClose=S.csi[n-1];
        var gapRet=(prev/lastClose-1)*100,baseLive=Math.abs(prev-lastClose)<0.02?base:base+M.alpha_250+M.beta_250*gapRet;
        var ret=(price/prev-1)*100,dw=M.alpha_250+M.beta_250*ret,wb=baseLive+dw;
        text('margin-estimate-static',num(wb,2)+'%');text('margin-model-delta',sign(dw,2)+' pp');color('margin-model-delta',dw);
        text('margin-estimate-date','行情 '+ts.slice(8,10)+':'+ts.slice(10,12)+':'+ts.slice(12,14)+' · 模型推算');
        text('margin-date','推算 '+ts.slice(0,4)+'-'+ts.slice(4,6)+'-'+ts.slice(6,8));
        text('margin-to-290',num(290-wb,2)+' pp');color('margin-to-290',290-wb);
        text('margin-to-230',num(wb-230,2)+' pp');color('margin-to-230',wb-230);
      }catch(e){text('margin-estimate-date','行情连接待重试 · 显示最近快照')}
      if(s.parentNode)s.parentNode.removeChild(s);
    };s.onerror=function(){if(s.parentNode)s.parentNode.removeChild(s)};document.head.appendChild(s);
  }
  live();setInterval(function(){if(tradingNow())live()},15000);setInterval(live,60000);

  function liveNational(){
    if(!nationalLive||location.protocol.indexOf('http')!==0)return;
    nationalLive.funds.forEach(function(f){window['v_'+f.symbol]=undefined});
    var symbols=nationalLive.funds.map(function(f){return f.symbol}).join(',');
    var s=document.createElement('script');s.src='https://qt.gtimg.cn/q='+symbols+'&r='+Math.random();
    s.onload=function(){
      try{
        var now={},prev={},ts='',valid=0;
        nationalLive.funds.forEach(function(f){
          var q=window['v_'+f.symbol];if(!q)return;
          var p=q.split('~'),price=parseFloat(p[3]),last=parseFloat(p[4]);
          if(!isFinite(last)||last<=0)return;
          if(!isFinite(price)||price<=0)price=last;
          now[f.group]=(now[f.group]||0)+f.shares*price;
          prev[f.group]=(prev[f.group]||0)+f.shares*last;
          if(!ts&&p[30])ts=p[30];
          valid+=1;
        });
        if(valid<nationalLive.funds.length)throw new Error('incomplete quotes');
        var totalValue=0,totalNet=0,returns={};
        Object.keys(nationalLive.groups).forEach(function(group){
          var g=nationalLive.groups[group],ratio=prev[group]>0?now[group]/prev[group]:1;
          var value=g.value*ratio;returns[group]=(value/g.net-1)*100;
          totalValue+=value;totalNet+=g.net;
        });
        var total=(totalValue/totalNet-1)*100;
        nationalLiveReady=true;
        text('national-return',sign(total,2)+'%');color('national-return',total);
        text('national-hs300',sign(returns['沪深300系'],2)+'%');color('national-hs300',returns['沪深300系']);
        text('national-star50',sign(returns['科创50系'],2)+'%');color('national-star50',returns['科创50系']);
        text('national-chinext',sign(returns['创业板系'],2)+'%');color('national-chinext',returns['创业板系']);
        if(ts){var dd=new Date(),bb=new Date(dd.getTime()+(dd.getTimezoneOffset()+480)*60000),tmd=(bb.getMonth()+1<10?'0':'')+(bb.getMonth()+1)+'-'+(bb.getDate()<10?'0':'')+bb.getDate();text('national-date',tmd+' 实时推算收益率');}
        text('national-live-note','盘中估算 · 基于 '+nationalLive.asof+' 收盘份额与实时价格');
      }catch(e){text('national-live-note','行情连接待重试 · 显示最近快照')}
      if(s.parentNode)s.parentNode.removeChild(s);
    };
    s.onerror=function(){text('national-live-note','行情连接待重试 · 显示最近快照');if(s.parentNode)s.parentNode.removeChild(s)};
    document.head.appendChild(s);
  }
  liveNational();setInterval(function(){if(tradingNow())liveNational()},15000);setInterval(liveNational,60000);
})();

"""Rebuild the IEEE paper from the recorded campaign using Tectonic."""
import json,os,subprocess
from tempfile import TemporaryDirectory
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from backend.tower.instance import STAMP,GRID,META,PROJECT
from run_all import interval
from pypdf import PdfReader

out=PROJECT/'report'
out.mkdir(exist_ok=True)
def read(name):
    obj=json.loads((PROJECT/'results'/(name+'.json')).read_text(encoding='utf8'))
    assert obj['team']==STAMP
    return obj.get('results',obj)
def table(name,header,rows):
    cols=len(rows[0])
    body='\n'.join(' & '.join(map(str,row))+r'\\' for row in rows)
    return (r'\begin{center}\footnotesize\textsc{'+name+r'}\par\smallskip\setlength{\tabcolsep}{3pt}\renewcommand{\arraystretch}{1.14}\begin{tabular}{l'+'r'*(cols-1)+r'}\toprule '+header+r'\\\midrule '+'\n'+body+r'\bottomrule\end{tabular}\par\smallskip\credit\end{center}')
def save(name,fig):
    fig.text(.5,.015,STAMP,ha='center',fontsize=5.7)
    fig.tight_layout(rect=[0,.055,1,1])
    fig.savefig(out/(name+'.pdf'))
    plt.close(fig)
    return r'\noindent\includegraphics[width=\linewidth]{'+name+'}'
def city(ax):
    from matplotlib.colors import ListedColormap
    ax.imshow(GRID,cmap=ListedColormap(['#303c4a','#f8f5ed','#c8ddad','#dba97d','#7eb9cf']),vmin=-1,vmax=3)
    for i,(r,c) in enumerate([META['start'],*META['delivery_stops']]):
        ax.scatter(c,r,c='#be3743',s=28,zorder=5)
        ax.annotate('D' if not i else str(i),(c,r),xytext=(3,5),textcoords='offset points',bbox=dict(fc='white',ec='none',pad=.6))
    ax.set(xlabel='Column',ylabel='Row')
plt.rcParams.update({'font.size':8,'axes.spines.top':False,'axes.spines.right':False,'axes.titlelocation':'left'})
fig,ax=plt.subplots(figsize=(3.55,3.48))
city(ax)
v={'map':save('city',fig)}
depth=read('rival_search')
assert len(depth)==12
pairs=list(zip(depth[::2],depth[1::2]))
assert all(a['value']==b['value'] and a['status']=='Solved' for a,b in pairs)
v['depth']=table('I. Search at a fixed position','Ply&M nodes&AB nodes&Cuts&Value',[(a['depth'],a['nodes'],b['nodes'],b['cutoffs'],a['value']) for a,b in pairs])
fig,ax=plt.subplots(figsize=(3.55,2.5))
for i,color in enumerate(['#bd5133','#176864']):
    ax.semilogy(range(1,7),[p[i]['nodes'] for p in pairs],'o-',label=pairs[0][i]['method'],color=color)
ax.set(xlabel='Search depth (plies)',ylabel='Nodes, log scale')
ax.legend(frameon=False)
v['curve']=save('pruning',fig)

tune=read('tuning')
v['tune']=table('II. Calibration, four games per setting','Safety&Survived&Stops&Score',[(c['weights']['safety'],sum(g['outcome']!='Loss' for g in c['runs']),sum(g['delivered'] for g in c['runs']),c['score']) for c in tune['candidates']])
v['chosen']=str(tune['selected']['safety'])
g=read('rival_games')
games=g['runs']
assert len(games)==30
v['games']=table('III. Held-out outcomes','Result&Count&Rate&95\\% Wilson interval',[(k,g['outcomes'].get(k,0),'%.1f'%(100*g['outcomes'].get(k,0)/len(games)),'%.1f to %.1f'%(100*l,100*h)) for k,(l,h) in g['proportions'].items()])
def ci(d,m=1):
    return '%.2f [%.2f, %.2f]'%tuple(d[k]*m for k in ['mean','ci95_low','ci95_high'])
v['replans']=ci(g['replans'])
for k in ['turns','slips','replans','delivered']:v[k+'sum']=str(sum(x[k] for x in games))
fig,axs=plt.subplots(2,1,figsize=(3.55,3.6),sharex=True)
for ax,k,label in zip(axs,['turns','replans'],['Turns played','Replans after slips']):
    ax.bar(range(30),[x[k] for x in games],color=['#b34b36' if x['outcome']=='Loss' else '#12685a' for x in games])
    ax.set_title(label)
axs[1].set_xlabel('Game index (seed minus 6716)')
v['gameplot']=save('games',fig)
csp=read('csp_comparison')
v['csp']=table('V. Scheduling runs','Size&Method&Tries&Seconds&Open&Penalty',[(r['parcels'],'BT' if r['method'].startswith('MRV') else 'MC',r['tried'],'%.3f'%(r['runtime_ms']/1000),r['unassigned'],r['conflict_score']) for r in csp])
fig,ax=plt.subplots(figsize=(3.55,2.1))
a=np.zeros((4,8),int)
for row in csp[0]['assignments']:a[int(row['vehicle'][1])-1,row['slot']]+=1
ax.imshow(a,cmap='BuGn',vmin=0,vmax=8)
for (i,j),n in np.ndenumerate(a):ax.text(j,i,str(n),ha='center',va='center',color='white' if n>=5 else 'black')
ax.set(yticks=range(4),yticklabels=['V1','V2','V3','V4'],xlabel='Departure slot')
v['loads']=save('loads',fig)
model=read('risk_model')
fig,ax=plt.subplots(figsize=(3.55,2.45))
pos=dict(Weather=(.34,.89),RushHour=(.68,.89),DriverFatigue=(.85,.36),PublicEvent=(.15,.61),Congestion=(.32,.38),Delay=(.55,.08))
for a,b in model['edges']:
    ax.annotate('',pos[b],pos[a],arrowprops=dict(arrowstyle='->',shrinkA=10,shrinkB=11,color='#2b4545',connectionstyle='arc3,rad=.13'))
for k,(x,y) in pos.items():ax.text(x,y,dict(DriverFatigue='Fatigue',PublicEvent='Event',RushHour='Rush').get(k,k),ha='center',va='center',bbox=dict(boxstyle='round',fc='#d5eee9',ec='#145c52'))
ax.axis('off')
v['bn']=save('network',fig)
for name,nodes in [('priors',model['nodes'][:4]),('cong',['Congestion']),('delay',['Delay'])]:
    entries=[]
    for node in nodes:
        for i,(a,b) in enumerate(zip(*model['counts'][node])):
            bits=format(i,'0%db'%len(model['parents'][node])) if model['parents'][node] else node
            entries.append((bits,a,b,'%.4f'%model['probabilities'][node][1][i]))
    v[name]=table(dict(priors='VI. Root variables',cong='VII. Congestion given W,R,E',delay='VIII. Delay given W,R,C,F')[name],'Input&Zero&One&$P(1)$',entries)
qs=read('risk_queries')
v['queries']=table('IX. Posterior estimates','Q&Exact&Draws&Kept&Estimate&Abs. error',[(i+1,'%.4f'%q['exact'],a['drawn'],a['accepted'],'%.4f'%a['probability'],'%.4f'%a['absolute_error']) for i,q in enumerate(qs) for a in q['sampling']])

routes=read('risk_routes')
fig,ax=plt.subplots(figsize=(3.55,3.6))
city(ax)
for key,color,sty in [('normal','#c34218','-'),('risk_aware','#143997','--')]:
    y,x=np.array(routes[key]['path']).T
    ax.plot(x,y,sty,color=color,lw=1.65,label=key.replace('_',' '))
ax.legend(loc='lower left',framealpha=.97)
v['routes']=save('routes',fig)
days=read('integrated_days')
runs=days['runs']
assert len(runs)==30
for i in range(10):
    for key in ['urgent_stops','weather','fatigue','public_event','seed']:
        assert runs[i][key]==runs[i+10][key]==runs[i+20][key]
v['days']=table('X. Daily observations','Seed&\\multicolumn{3}{c}{On time}&\\multicolumn{3}{c}{Interceptions}',[(6716+i,*[runs[i+j*10][k] for k in ('on_time','interceptions') for j in range(3)]) for i in range(10)])
metrics=[('on_time_rate','On time (\\%)',100),('total_cost','Cost',1),('interceptions','Captures',1)]
v['means']=table('XI. Ten-day means and 95\\% intervals','Policy&Measure&Mean [limits]',[(r['configuration'],label,ci(r[k],m)) for k,label,m in metrics for r in days['summary']])
v['diff']=table('XII. Paired differences','Contrast&Measure&Mean [limits]',[(f'C{a} $-$ C{b}',label,ci(interval(runs[10*a+i][k]-runs[10*b+i][k] for i in range(10)),m)) for a,b in [(1,0),(2,1)] for k,label,m in metrics])
fig,axs=plt.subplots(3,1,figsize=(3.55,4.2),sharex=True)
for ax,(k,label,m) in zip(axs,metrics):
    for i,color in enumerate(['#9e4e18','#186795','#14835f']):
        ax.plot(range(10),[r[k]*m for r in runs[10*i:10*i+10]],'o-',ms=3,lw=1,label=f'C{i}',color=color)
    ax.set_ylabel(label.replace('\\',''))
axs[0].legend(ncol=3,loc='lower left',fontsize=6)
axs[-1].set(xticks=range(10),xlabel='Day index (seed minus 6716)')
v['trajectory']=save('daily',fig)
live=read('dispatcher')['requests']
assert len(live)==10 and all(r['status']=='Completed' for r in live)
v['live']=table('XIII. Live tool selection','Case&Expected&Observed&Check',[(i+1,(r['expected_tool'] or 'Clarify').replace('_',' '),', '.join(c['tool'].replace('_',' ') for c in r['calls']) or 'No call','Pass' if r['passed'] else 'Fail') for i,r in enumerate(live)])
text=(out/'paper.in').read_text(encoding='utf8')
for k,value in dict(v,team=STAMP).items():text=text.replace('@@'+k+'@@',value)
assert '@@' not in text
(out/'tower.tex').write_text(text,encoding='utf8')
# Publish the renamed PDF after the new build passes validation.
with TemporaryDirectory(dir=out) as temporary:
    subprocess.run(
        ['tectonic', '--untrusted', '--outdir', temporary, 'tower.tex'],
        cwd=out,
        check=True,
    )
    compiled = Path(temporary) / 'tower.pdf'
    pages = [page.extract_text() for page in PdfReader(compiled).pages]
    assert len(pages) == 10 and all('508313' in page and 'Majid' in page for page in pages)
    compiled.replace(out / 'Final_PRoject.pdf')
print(STAMP, 'Built report/Final_PRoject.pdf (10 pages)')

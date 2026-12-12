import asyncio, json, re, subprocess, pathlib, datetime, email.utils, tempfile
import xml.sax.saxutils as xml
import edge_tts
ROOT=pathlib.Path(__file__).resolve().parents[1]
page=ROOT/'giza-u5.html'
html=page.read_text(encoding='utf-8')
topics=json.loads(html.split('const T=',1)[1].split(',Q=',1)[0])
base='https://xtronzio.github.io/audiogela-4eso-2026-27/'
async def generate(t,lang,voices):
    name=f'giza-u5-t{t["n"]:02d}-{lang}'+('-v2' if lang=='eu' else '')+'.mp3'
    dest=ROOT/name
    text=t[lang]+'. '+ ' '.join(t[lang+'Text'])
    # Match the most recent previously published Basque episodes (U1 T05/T06).
    # Never select an alternative voice automatically.
    voice='es-ES-XimenaNeural' if lang=='eu' else 'es-ES-ElviraNeural'
    if not any(v['ShortName']==voice for v in voices):
        raise RuntimeError('Required voice unavailable: '+voice)
    print(f'{name}: {voice}',flush=True)
    if not dest.exists() or dest.stat().st_size<1000:
        with tempfile.TemporaryDirectory() as tmp:
            raw=pathlib.Path(tmp)/'raw.mp3'
            await edge_tts.Communicate(text,voice,rate='-3%').save(str(raw))
            subprocess.run(['ffmpeg','-v','error','-y','-i',str(raw),'-ac','1','-b:a','48k','-metadata',f'comment=Voice: {voice}','-metadata','artist=AUDIO GELA',str(dest)],check=True)
    secs=round(float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','default=noprint_wrappers=1:nokey=1',str(dest)])))
    assert secs>10 and dest.stat().st_size>1000
    return (t,lang,name,secs,dest.stat().st_size)
async def main():
    voices=await edge_tts.list_voices()
    data=[]
    for t in topics:
        for lang in ('es','eu'):
            data.append(await generate(t,lang,voices))
    now=email.utils.format_datetime(datetime.datetime.now(datetime.timezone.utc),usegmt=True)
    oldrss=(ROOT/'feed.xml').read_text(encoding='utf-8')
    existing={m.group(1):m.group(0) for m in re.finditer(r'<item>(?:(?!</item>).)*?<guid isPermaLink="false">(audiogela-4eso-u5-[^<]+)</guid>(?:(?!</item>).)*?</item>',oldrss,flags=re.S)}
    entries=[]
    for t,lang,name,secs,size in data:
        guid=f'audiogela-4eso-u5-t{t["n"]}-{lang}'
        if lang=='es' and guid in existing:
            entries.append(existing[guid])
            continue
        title=xml.escape('HISTORIA · GIZA · '+('CAST' if lang=='es' else 'EUS')+' · U5 · T'+str(t['n'])+' — '+t[lang])
        entries.append(f'<item><title>{title}</title><link>{base}giza-u5.html?lang={lang}</link><description>{xml.escape(t[lang+"Text"][0])}</description><guid isPermaLink="false">audiogela-4eso-u5-t{t["n"]}-{lang}</guid><pubDate>{now}</pubDate><enclosure url="{base}{name}" length="{size}" type="audio/mpeg"/><itunes:duration>{secs//60}:{secs%60:02d}</itunes:duration><itunes:season>{3 if lang=="es" else 4}</itunes:season><itunes:episode>{t["n"]}</itunes:episode><itunes:episodeType>full</itunes:episodeType><itunes:explicit>false</itunes:explicit></item>')
    feed=ROOT/'feed.xml'
    rss=feed.read_text(encoding='utf-8')
    rss=re.sub(r'<!-- U5-AUDIO-START -->.*?<!-- U5-AUDIO-END -->\s*','',rss,flags=re.S)
    rss=re.sub(r'<lastBuildDate>.*?</lastBuildDate>',f'<lastBuildDate>{now}</lastBuildDate>',rss,count=1)
    rss=rss.replace('<channel>','<channel>\n<!-- U5-AUDIO-START -->\n'+'\n'.join(entries)+'\n<!-- U5-AUDIO-END -->',1)
    import xml.etree.ElementTree as ET
    ET.fromstring(rss)
    feed.write_text(rss,encoding='utf-8')
    updated=page.read_text(encoding='utf-8')
    old='function speak(n){stop();'
    new='function speak(n){stop();const a=document.getElementById("mp3-"+n);if(a){a.play();return;}'
    if old in updated and new not in updated:
        updated=updated.replace(old,new,1)
    old2="t.page+'</small><h2>'+t.n+'. '+t[lang]+'</h2><div class=\"actions\">"
    new2="t.page+'</small><h2>'+t.n+'. '+t[lang]+'</h2><audio id=\"mp3-'+t.n+'\" controls preload=\"none\" style=\"width:100%\" src=\"giza-u5-t'+String(t.n).padStart(2,'0')+'-'+lang+'.mp3\"></audio><div class=\"actions\">"
    if 'id="mp3-' not in updated:
        assert old2 in updated
        updated=updated.replace(old2,new2,1)
    updated=updated.replace("function stop(){if(","function stop(){document.querySelectorAll('audio').forEach(a=>a.pause());if(",1) if "function stop(){if(" in updated else updated
    updated=updated.replace('Entzuteko: gailuko ahots sintetikoa erabiltzen da; euskarazko ahotsa instalatuta egon behar da. Ez da MP3 podcasta.','MP3 podcastak: entzun hemen edo Apple Podcasts bidez.').replace('Escucha mediante voz sintética del dispositivo; para euskera se necesita una voz compatible. No es un podcast MP3.','Podcasts MP3: escucha aquí o desde Apple Podcasts.')
    updated=updated.replace("+'-'+lang+'.mp3", "+'-'+lang+(lang==='eu'?'-v2':'')+'.mp3")
    if "lang==='eu'?'-v2'" not in updated:
        raise RuntimeError('Could not update Basque audio URLs')
    page.write_text(updated,encoding='utf-8')
    idx=ROOT/'index.html'
    ix=idx.read_text(encoding='utf-8').replace('La lectura utiliza la voz del dispositivo, no el RSS.','Audios MP3 y RSS disponibles.').replace('Gailuko ahots sintetikoa.','MP3 audioak eta RSSa erabilgarri.')
    idx.write_text(ix,encoding='utf-8')
if __name__=='__main__':
    asyncio.run(main())

import asyncio, json, re, subprocess, pathlib, datetime, email.utils, tempfile
import xml.sax.saxutils as xml
import edge_tts
import os, sys
ROOT=pathlib.Path(__file__).resolve().parents[1]
page=ROOT/'giza-u5.html'
html=page.read_text(encoding='utf-8')
topics=json.loads(html.split('const T=',1)[1].split(',Q=',1)[0])
base='https://xtronzio.github.io/audiogela-4eso-2026-27/'
# Spoken-only normalization; written study material remains unchanged.
SPOKEN = {
    'XX.': 'Hogeigarren',
    '1929an': 'mila bederatziehun eta hogeita bederatzian',
    '%44,8': 'ehuneko berrogeita lau koma zortzi',
    '1926tik': 'mila bederatziehun eta hogeita seitik',
    '1920ko': 'mila bederatziehun eta hogeiko',
    '1872an': 'mila zortziehun eta hirurogeita hamabian',
    '1893an': 'mila zortziehun eta laurogeita hamahiruan',
    '1931ko': 'mila bederatziehun eta hogeita hamaikako',
    '1933ko': 'mila bederatziehun eta hogeita hamahiruko',
    '1919tik': 'mila bederatziehun eta hemeretzitik',
    '1922ra': 'mila bederatziehun eta hogeita bira',
    '1919an': 'mila bederatziehun eta hemeretzian',
    '1921ean': 'mila bederatziehun eta hogeita batean',
    '1922ko': 'mila bederatziehun eta hogeita biko',
    'III.a': 'hirugarrena',
    'AEBek': 'Ameriketako Estatu Batuek',
    'AEBetako': 'Ameriketako Estatu Batuetako',
    'new womana': 'emakume berria',
    'new woman': 'emakume berri',
}
def normalize_eu(text):
    for old,new in SPOKEN.items():
        text=text.replace(old,new)
    if re.search(r'[0-9%]|\b[IVXLCDM]{2,}\b',text):
        raise ValueError('Unexpanded numbers in Basque narration: '+text)
    return text

def ahotts_setup(directory):
    source=directory/'ahotts-source'
    subprocess.run(['git','clone','--quiet','https://github.com/hitz-zentroa/aHoTTS.git',str(source)],check=True)
    subprocess.run(['git','checkout','--quiet','db56c5dd27a692b76cd23f7d784c9c465f6a9a18'],cwd=source,check=True)
    subprocess.run([sys.executable,'-m','pip','install','huggingface_hub'],check=True)
    from huggingface_hub import hf_hub_download
    import shutil
    model=source/'ahotts/voices/eu/maider'
    model.mkdir(parents=True,exist_ok=True)
    shutil.copy2(hf_hub_download(repo_id='HiTZ/TTS-eu_maider',filename='vits.onnx'),model/'vits.onnx')
    engine=source/'ahotts/tts'
    engine.chmod(0o755)
    return source

def synthesize_eu(t,dest,source):
    paragraphs=[t['eu']]+t['euText']
    env=dict(os.environ)
    env['LD_LIBRARY_PATH']=str(source)+':'+env.get('LD_LIBRARY_PATH','')
    with tempfile.TemporaryDirectory() as tmp:
        tmp=pathlib.Path(tmp)
        segments=[]
        for paragraph in paragraphs:
            normalized=normalize_eu(paragraph)
            for sentence in re.split(r'(?<=[.!?])\s+',normalized):
                sentence=sentence.strip()
                if not sentence: continue
                wav=tmp/f'{len(segments):03d}.wav'
                print('EUS:',sentence,flush=True)
                subprocess.run([str(source/'ahotts/tts'),'-Lang=eu','-Method=Vits','-HDic=./ahotts/dicts/eu/eu_dicc','-voice_path=./ahotts/voices/eu/maider',str(wav)],input=(sentence+'\n').encode('iso-8859-1'),cwd=source,env=env,check=True,timeout=180)
                if not wav.exists() or wav.stat().st_size<1000:
                    raise RuntimeError('AhoTTS did not create valid audio: '+sentence)
                segments.append(wav)
        manifest=tmp/'segments.txt'
        manifest.write_text(''.join(f"file '{p}'\n" for p in segments))
        subprocess.run(['ffmpeg','-v','error','-y','-f','concat','-safe','0','-i',str(manifest),'-ac','1','-b:a','64k','-metadata','artist=AUDIO GELA','-metadata','comment=Maider, HiTZ/Aholab UPV/EHU (CC BY 4.0); numbers verbalized in Basque',str(dest)],check=True)

async def generate(t,lang,voices,source):
    name=f'giza-u5-t{t["n"]:02d}-{lang}'+('-v4' if lang=='eu' else '')+'.mp3'
    dest=ROOT/name
    text=t[lang]+'. '+ ' '.join(t[lang+'Text'])
    if lang=='eu':
        if not dest.exists() or dest.stat().st_size<1000:
            synthesize_eu(t,dest,source)
    elif not dest.exists() or dest.stat().st_size<1000:
        with tempfile.TemporaryDirectory() as tmp:
            raw=pathlib.Path(tmp)/'raw.mp3'
            await edge_tts.Communicate(text,'es-ES-ElviraNeural',rate='-3%').save(str(raw))
            subprocess.run(['ffmpeg','-v','error','-y','-i',str(raw),'-ac','1','-b:a','48k',str(dest)],check=True)
    secs=round(float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration','-of','default=noprint_wrappers=1:nokey=1',str(dest)])))
    assert secs>10 and dest.stat().st_size>1000
    return (t,lang,name,secs,dest.stat().st_size)
async def main():
    # Validate every spoken paragraph before downloading the model.
    for t in topics:
        for p in [t['eu']]+t['euText']:
            normalize_eu(p)
    data=[]
    with tempfile.TemporaryDirectory() as directory:
        source=ahotts_setup(pathlib.Path(directory))
        for t in topics:
            for lang in ('es','eu'):
                data.append(await generate(t,lang,[],source))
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
    updated=updated.replace("lang==='eu'?'-v2'","lang==='eu'?'-v4'")
    if "lang==='eu'?'-v4'" not in updated:
        raise RuntimeError('Could not update Basque audio URLs')
    updated=updated.replace('MP3 podcastak: entzun hemen edo Apple Podcasts bidez.','MP3 podcastak: Maider ahotsa, HiTZ/Aholab (UPV/EHU, CC BY 4.0). Zenbakiak euskaraz idatzita locuziorako.')
    page.write_text(updated,encoding='utf-8')
    idx=ROOT/'index.html'
    ix=idx.read_text(encoding='utf-8').replace('La lectura utiliza la voz del dispositivo, no el RSS.','Audios MP3 y RSS disponibles.').replace('Gailuko ahots sintetikoa.','MP3 audioak eta RSSa erabilgarri.')
    idx.write_text(ix,encoding='utf-8')
if __name__=='__main__':
    asyncio.run(main())

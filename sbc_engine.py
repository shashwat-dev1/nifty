"""SBC workbook formula port. Separate from KP; true node, no self Vedha hits."""
from datetime import datetime, timezone
from pathlib import Path
import swisseph as swe

GRAHAS = ('Sun','Moon','Mars','Mercury','Jupiter','Venus','Saturn','Rahu','Ketu')
IDS = (swe.SUN,swe.MOON,swe.MARS,swe.MERCURY,swe.JUPITER,swe.VENUS,swe.SATURN,swe.TRUE_NODE)
NAKSHATRAS = ('Ashwini','Bharani','Krittika','Rohini','Mrigashira','Ardra','Punarvasu','Pushya','Ashlesha','Magha','P.Phalguni','U.Phalguni','Hasta','Chitra','Swati','Vishakha','Anuradha','Jyeshta','Moola','P.Ashadha','U.Ashadha','Shravana','Dhanishta','Shatabhisha','P.Bhadrapad','U.Bhadrapad','Revati')
VERSION = 'sbc-workbook-1'

def bias(score, config):
    a,b,c,d=config['thresholds']
    return 'Strong Teji' if score>=a else 'Teji' if score>=b else 'Samaan' if score>c else 'Mandi' if score>d else 'Strong Mandi'

def interactions(nakshatras, retrograde, config):
    """Rows are affecting grahas; columns are reference grahas, as in Excel."""
    hits=[]; matrix=[]
    for i,nak in enumerate(nakshatras):
        targets=config['vedha'][nak]
        row=[0 if i==j else targets.count(ref)+int(nak==ref) for j,ref in enumerate(nakshatras)]
        sign,direct,vakri=config['weights'][i]
        weight=vakri if retrograde[i] else direct
        hits.append(row); matrix.append([sign*weight*x for x in row])
    return hits,matrix,[sum(row[j] for row in matrix) for j in range(9)]

def calculate(when, config, ephe_path):
    if when.tzinfo is None: raise ValueError('Timezone required')
    if not all((Path(ephe_path)/f).is_file() for f in ('sepl_18.se1','semo_18.se1')):
        raise ValueError('Verified Swiss ephemeris files unavailable')
    utc=when.astimezone(timezone.utc)
    jd=swe.julday(utc.year,utc.month,utc.day,utc.hour+utc.minute/60+utc.second/3600)
    swe.set_ephe_path(str(ephe_path));swe.set_sid_mode(swe.SIDM_LAHIRI)
    longs=[];speeds=[]
    for body in IDS:
        result,flags=swe.calc_ut(jd,body,swe.FLG_SWIEPH|swe.FLG_SIDEREAL|swe.FLG_SPEED)
        if not flags&swe.FLG_SWIEPH:raise ValueError('Swiss ephemeris fallback rejected')
        longs.append(round(result[0]%360,4));speeds.append(result[3])
    longs.append(round((longs[7]+180)%360,4));speeds.append(speeds[7])
    nak=[NAKSHATRAS[int((x%360)/(360/27))] for x in longs]
    retro=[2<=i<=6 and s<0 for i,s in enumerate(speeds)]
    hits,matrix,scores=interactions(nak,retro,config)
    return {'timestamp':when.isoformat(),'longitudes':longs,'speeds':speeds,'nakshatras':nak,'retrograde':retro,'scores':scores}

def expand(record, config):
    hits,matrix,scores=interactions(record['nakshatras'],record['retrograde'],config)
    if scores!=record['scores']:raise ValueError('SBC archive score integrity failure')
    return {**record,'hits':hits,'matrix':matrix,'grahas':[
        {'name':name,'longitude':record['longitudes'][i],'nakshatra':record['nakshatras'][i],
         'pada':int((record['longitudes'][i]%(360/27))/(360/108))+1,
         'motion':'Vakri' if record['retrograde'][i] else 'Direct','targets':config['vedha'][record['nakshatras'][i]],
         'score':scores[i],'bias':bias(scores[i],config)} for i,name in enumerate(GRAHAS)]}

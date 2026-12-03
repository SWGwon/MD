from pathlib import Path
import csv,json,datetime
BASE=Path('/home/sgwon/MD')
OUT=BASE/'results/truck2/20261006_campaign'
OLD=BASE/'results/truck2/20261002_time_stability'
RAW=Path('/media/sgwon/ed91ed45-edc5-4a79-8af1-290480619b03/truck2')
KST=datetime.timezone(datetime.timedelta(hours=9))
def inventory(): return json.loads((OUT/'inventory.json').read_text())
def writecsv(path,rows):
 with path.open('w',newline='',encoding='utf-8-sig') as f:
  w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def readcsv(path):return list(csv.DictReader(path.open(encoding='utf-8-sig')))
def stamp(t):return datetime.datetime.fromtimestamp(float(t),KST).strftime('%m/%d %H:%M:%S')

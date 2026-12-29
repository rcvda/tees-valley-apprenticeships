#!/usr/bin/env python3
"""Reproducible builder for the Tees Valley apprenticeships (live picture) dashboard.
Reads the held DfE Apprenticeships release from the RCVDA Data store and writes
data/apprenticeships-data.json. Raw CSVs stay out of the repo (read from the zip)."""
import json, os, sys, zipfile, datetime
import pandas as pd

HOME = os.path.expanduser("~")
DATA = os.path.join(HOME, "mnt", "OneDrive-RCVDA-RCVDA", "Data", "Department for Education (DfE)", "Apprenticeships")
REL  = os.path.join(DATA, "2024-25 Apprenticeships", "apprenticeships_2024-25.zip")
XLSX = os.path.join(DATA, "2010 to 2019-20 Apprenticeship Starts (since May 2010)", "201920-July_totals-since-may-2010-and-2015.xlsx")
OUT  = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "apprenticeships-data.json")

GSS = {"Hartlepool":"E06000001","Middlesbrough":"E06000002","Redcar & Cleveland":"E06000003",
       "Stockton-on-Tees":"E06000004","Darlington":"E06000005"}
CODE2NAME = {v:k for k,v in GSS.items()}
BOROUGHS = ["Darlington","Hartlepool","Middlesbrough","Redcar & Cleveland","Stockton-on-Tees"]
TV="Tees Valley"; NE="North East"; ENG="England"
ENG_CODE="E92000001"; NE_CODE="E12000001"

def yp(tp):  # 201920 -> 2019/20
    s=str(tp); return s[:4]+"/"+s[4:]
def num(x):
    v=pd.to_numeric(x, errors="coerce")
    return None if pd.isna(v) else int(round(float(v)))

z=zipfile.ZipFile(REL)
def rd(member): 
    with z.open(member) as f: return pd.read_csv(f, dtype=str)

report=[]
# ---------- 1. borough rich cuts 2019/20+ (pcon-lad) ----------
lad=rd("data/app-geography-pcon-lad-202425-q4.csv")
lad["yp"]=lad.time_period.map(yp)
cuts_years=sorted(lad.yp.unique())
def area_rows(df, area):
    if area in GSS: return df[(df.geographic_level=="Local authority district")&(df.lad_code==GSS[area])]
    if area==ENG:   return df[(df.geographic_level=="National")&(df.country_code==ENG_CODE)]
    if area==NE:    return df[(df.geographic_level=="Regional")&(df.region_code==NE_CODE)]
    return None
def val(df, area, year, level="Total", age="Total", sex="Total", ind="starts"):
    if area==TV:
        tot=0; any_=False
        for b in BOROUGHS:
            v=val(df,b,year,level,age,sex,ind)
            if v is not None: tot+=v; any_=True
        return tot if any_ else None
    r=area_rows(df,area)
    r=r[(r.yp==year)&(r.apps_level==level)&(r.age_summary==age)&(r.sex==sex)]
    if r.empty: return None
    return num(r.iloc[0][ind])

AREAS=BOROUGHS+[TV,NE,ENG]
LEVELS=["Intermediate Apprenticeship","Advanced Apprenticeship","Higher Apprenticeship"]
LVL_SHORT={"Intermediate Apprenticeship":"Intermediate","Advanced Apprenticeship":"Advanced","Higher Apprenticeship":"Higher"}
AGES=["Under 19","19-24","25+"]; SEXES=["Male","Female"]

headline={a:{} for a in AREAS}
by_level={a:{} for a in AREAS}; by_age={a:{} for a in AREAS}; by_sex={a:{} for a in AREAS}
for a in AREAS:
    for y in cuts_years:
        headline[a][y]={k:val(lad,a,y,ind=k) for k in ("starts","achievements","participation")}
        by_level[a][y]={LVL_SHORT[l]:val(lad,a,y,level=l) for l in LEVELS}
        by_age[a][y]={ag:val(lad,a,y,age=ag) for ag in AGES}
        by_sex[a][y]={sx:val(lad,a,y,sex=sx) for sx in SEXES}
report.append(f"Rich cuts years: {cuts_years[0]}..{cuts_years[-1]} ({len(cuts_years)})")

# ---------- 2. per capita (population file) ----------
pop=rd("data/app-geography-population-202425-q4.csv"); pop["yp"]=pop.time_period.map(yp)
per_capita={a:{} for a in BOROUGHS+[NE,ENG]}
def pop_row(area,year):
    base=pop[(pop.apps_level=="Total")&(pop.age_summary=="Total")&(pop.yp==year)]
    if area in GSS: r=base[(base.geographic_level=="Local authority district")&(base.lad_code==GSS[area])]
    elif area==ENG: r=base[base.geographic_level=="National"]
    elif area==NE:  r=base[(base.geographic_level=="Regional")&(base.region_code==NE_CODE)]
    else: return None
    return None if r.empty else r.iloc[0]
for a in BOROUGHS+[NE,ENG]:
    for y in cuts_years:
        r=pop_row(a,y)
        if r is None: continue
        per_capita[a][y]={"starts":num(r.get("starts")),"population":num(r.get("population_estimate")),
                          "per100k":(None if pd.isna(pd.to_numeric(r.get("starts_rate_per_100000_population"),errors="coerce"))
                                     else round(float(r.get("starts_rate_per_100000_population")),1))}

# ---------- 3. ethnicity + SSA snapshot 2024/25 (geography-detailed) ----------
det=rd("data/app-geography-detailed-202425-q4.csv"); det["yp"]=det.time_period.map(yp)
snap=sorted(det.yp.unique())[-1]
det=det[det.yp==snap]
def det_area(area):
    if area in GSS: return det[(det.geographic_level=="Local authority district")&(det.lad_code==GSS[area])]
    if area==NE: return det[(det.geographic_level=="Regional")&(det.region_code==NE_CODE)]
    if area==ENG: return det[det.geographic_level=="National"]
    return None
ETH_LABELS=[("Asian / Asian British","Asian or Asian British"),
 ("Black / African / Caribbean / Black British","Black, African, Caribbean or Black British"),
 ("Mixed / Multiple ethnic groups","Mixed or multiple ethnic groups"),
 ("White","White"),("Other ethnic group","Other ethnic group"),("Unknown","Not known")]
def eth_relabel(d):
    extra=set(d)-{k for k,_ in ETH_LABELS}
    assert not extra, "Unmapped DfE ethnicity labels: %s"%sorted(extra)
    return {n:d[k] for k,n in ETH_LABELS if k in d}
ethnicity={a:{} for a in BOROUGHS+[TV,NE,ENG]}
ssa={a:{} for a in BOROUGHS+[TV,NE,ENG]}
def agg(area, col, filt):
    if area==TV:
        out={}
        for b in BOROUGHS:
            for k,v in agg(b,col,filt).items():
                if v is not None: out[k]=out.get(k,0)+v
        return out
    d=det_area(area)
    d=d[(d.sex=="Total")&(d.apps_level=="Total")]
    if col=="ethnicity_major": d=d[d.ssa_tier_1=="Total"]
    else: d=d[d.ethnicity_major=="Total"]
    out={}
    for k,g in d.groupby(col):
        if k=="Total": continue
        out[k]=num(g.starts.map(lambda x: pd.to_numeric(x,errors="coerce")).sum())
    return out
for a in BOROUGHS+[TV,NE,ENG]:
    ethnicity[a]=eth_relabel(agg(a,"ethnicity_major",None))
    ssa[a]=agg(a,"ssa_tier_1",None)
report.append(f"Snapshot year (ethnicity/SSA): {snap}")

# ---------- 4. long starts trend 2010/11..2018/19 (xlsx) + splice 2019/20+ ----------
import openpyxl
wb=openpyxl.load_workbook(XLSX, read_only=True, data_only=True)
def sheet_rows(name):
    ws=wb[name]; return [list(r) for r in ws.iter_rows(values_only=True)]
la=sheet_rows("la_2010"); hdr=la[1]
yrcols={}
for i,h in enumerate(hdr):
    if h and "/" in str(h) and "reported" not in str(h) and "Q4" not in str(h):
        yrcols[str(h).strip()]=i
trend_years_x=[y for y in yrcols]  # 2010/11..2019/20? excludes reported-to-date 2019/20
xls_name={"Redcar and Cleveland":"Redcar & Cleveland","Stockton-on-Tees":"Stockton-on-Tees",
          "Darlington":"Darlington","Hartlepool":"Hartlepool","Middlesbrough":"Middlesbrough"}
start_trend={a:{} for a in BOROUGHS+[TV,NE,ENG]}
# England early = sum of all LA rows; NE early from region_2010
for yr,ci in yrcols.items():
    eng_sum=0
    for row in la[2:]:
        if not row or row[0] is None: continue
        v=pd.to_numeric(row[ci],errors="coerce")
        if not pd.isna(v): eng_sum+=v
    start_trend[ENG][yr]=int(round(eng_sum))
for row in la[2:]:
    nm=str(row[0]).strip() if row and row[0] else ""
    if nm in xls_name:
        a=xls_name[nm]
        for yr,ci in yrcols.items():
            start_trend[a][yr]=num(row[ci])
reg=sheet_rows("region_2010"); rhdr=reg[1]
rcols={str(h).strip():i for i,h in enumerate(rhdr) if h and "/" in str(h) and "reported" not in str(h) and "Q4" not in str(h)}
for row in reg[2:]:
    if row and row[0] and "north east" in str(row[0]).strip().lower():
        for yr,ci in rcols.items():
            if yr in yrcols: start_trend[NE][yr]=num(row[ci])
# TV early = sum of five boroughs
for yr in yrcols:
    s=sum(start_trend[b].get(yr,0) or 0 for b in BOROUGHS)
    start_trend[TV][yr]=s
# splice full-year 2019/20..2024/25 from pcon-lad (overwrite the partial 2019/20)
for a in BOROUGHS+[TV,NE,ENG]:
    for y in cuts_years:
        v=val(lad,a,y,ind="starts")
        if v is not None: start_trend[a][y]=v
spine_years=sorted(set(list(yrcols.keys())+cuts_years), key=lambda s:(int(s[:4])))
# drop the partial standalone 2019/20 dupes handled by overwrite above
report.append(f"Spine years: {spine_years[0]}..{spine_years[-1]} ({len(spine_years)})")
report.append("TV total starts (spine): "+", ".join(f"{y}:{start_trend[TV].get(y)}" for y in spine_years))

# ---------- 5. context: levy, provider type, achievement rate, vacancies ----------
summ=rd("data/app-latest-summary-full-year-API-202425-q4.csv"); summ["yp"]=summ.time_period.map(yp)
ctx_years=sorted(summ.yp.unique())
def summ_area(area):
    if area==ENG: return summ[summ.geographic_level=="National"]
    if area==NE:  return summ[(summ.geographic_level=="Regional")&(summ.region_code==NE_CODE)]
    return None
levy={a:{} for a in [NE,ENG]}; provider={a:{} for a in [NE,ENG]}
for a in [NE,ENG]:
    d=summ_area(a)
    for y in ctx_years:
        dy=d[(d.yp==y)&(d.apprenticeship_level=="Total")&(d.age_youth_adult=="Total")&(d.age_group=="Total")]
        base=dy[dy.provider_type=="Total"]; fl={}
        for ft,g in base.groupby("funding_type"):
            if ft=="Total": continue
            fl[ft]=num(pd.to_numeric(g.start_count,errors="coerce").sum())
        if fl: levy[a][y]=fl
        basep=dy[dy.funding_type=="Total"]; pv={}
        for pt,g in basep.groupby("provider_type"):
            if pt=="Total": continue
            pv[pt]=num(pd.to_numeric(g.start_count,errors="coerce").sum())
        if pv: provider[a][y]=pv
narts=rd("data/app-narts-provider-type.csv"); narts["yp"]=narts.time_period.map(yp)
ach_rate={ENG:{}}
nn=narts[(narts.geographic_level=="National")&(narts.provider_type=="Total")&(narts.ssa_tier_1=="Total")&(narts.level=="Total")&(narts.age_youth_adult=="Total")&(narts.age_group=="Total")]
for _,r in nn.iterrows():
    ar=pd.to_numeric(r.get("achievement_rate"),errors="coerce")
    if not pd.isna(ar): ach_rate[ENG][r.yp]=round(float(ar),1)
vac=rd("data/app-vacancies-adverts-202425-q4.csv"); vac["yp"]=vac.time_period.map(yp)
ve=vac[vac.geographic_level=="National"].copy()
if "Total" in set(ve.apps_level_faa.dropna().unique()): ve=ve[ve.apps_level_faa=="Total"]
# DfE lists each month plus a yearly "Total" row, so read the Total row only. A year counts once all 12 months are in.
vacancies={ENG:{}}
for y,g in ve.groupby("yp"):
    is_total=g.month.str.strip().str.lower()=="total"
    if g[~is_total].month.nunique()!=12: continue
    assert is_total.sum()==1, f"vacancies {y}: expected one Total row"
    t=g[is_total].iloc[0]
    for k in ("vacancies","adverts"):
        months=pd.to_numeric(g[~is_total][k],errors="coerce").sum()
        assert abs(months-num(t[k]))<=60, f"{k} {y}: months sum to {months}, Total row says {t[k]}"
    vacancies[ENG][y]={"vacancies":num(t.vacancies),"adverts":num(t.adverts)}


# ---------- 6. provider funding (final funded values, 2018/19..2024/25) ----------
# 2017/18 is left out: DfE's file for that year has no levy column, so its totals are not comparable.
FFV = os.path.join(HOME,"mnt","OneDrive-RCVDA-RCVDA","Data","Department for Education (DfE)","Further Education and Skills")
OFSTED = os.path.join(HOME,"mnt","OneDrive-RCVDA-RCVDA","Data","Ofsted","FE and Skills Provider List","Further_education_and_skills_-_as_at_31_August_2026.csv")
FFV_FILES=[("2018-19","2018-19_Delivered_and_Funded-_version_1.1__13-07-2020.xlsx"),
 ("2019-20","2019_20_Funded_Publication_version1_.xlsx"),
 ("2020-21","2020_21_Funded_Publication_version1_.xlsx"),
 ("2021-22","2021_to_2022_final_funding_values.ods"),
 ("2022-23","2022_to_2023_funding_values__March_2025___1_.ods"),
 ("2023-24","Final_funded_values_data__2023_to_2024__September_2025_.ods"),
 ("2024-25","2024_to_2025_final_funding_values_.xlsx")]
TV_LAS={"Darlington","Hartlepool","Middlesbrough","Redcar and Cleveland","Stockton-on-Tees"}
PF_OVERRIDE={
 "10004589":("North East","Middlesbrough"),
 "10005414":("North East","Redcar and Cleveland"),
 "10005775":("North East","Middlesbrough"),
}
def pf_classify(h):
    u=str(h).upper()
    if "DELIVERED" in u: return None
    if not (("APPRENTICE" in u) or ("APPS LEVY" in u)): return None
    if "CARRY" in u: return "other"
    if "NON-LEVY" in u or "NON LEVY" in u: return "nonlevy"
    if "LEVY" in u: return "levy"
    return "other"
def pf_num(v):
    try: return float(v)
    except: return 0.0
_of=pd.read_csv(OFSTED,dtype=str,encoding="utf-8-sig")
OF_REG=dict(zip(_of["Provider UKPRN"],_of["Region"]))
OF_LA=dict(zip(_of["Provider UKPRN"],_of["Local authority"]))
OF_NM=dict(zip(_of["Provider UKPRN"],_of["Provider name"]))
def pf_rla(u,basis):
    if basis=="adjusted" and u in PF_OVERRIDE: return PF_OVERRIDE[u]
    return (OF_REG.get(u), OF_LA.get(u))
FY=[y for y,_ in FFV_FILES]
BASES=("registered","adjusted")
pf_nat={b:{ENG:{},NE:{},TV:{}} for b in BASES}
pf_prov={b:{} for b in BASES}
pf_cov={}
for _y,_fn in FFV_FILES:
    _xl=pd.ExcelFile(os.path.join(FFV,_y+" Final Funded Values to Training Providers",_fn)); _sh=_xl.sheet_names[0]
    _raw=_xl.parse(_sh,header=None,dtype=str)
    _hi=next(i for i in range(45) if any("UKPRN" in str(x).upper() for x in _raw.iloc[i].tolist()))
    _cols=[str(x).replace("\n"," ").strip() for x in _raw.iloc[_hi].tolist()]
    _ukc=next(j for j,c in enumerate(_cols) if "UKPRN" in c.upper())
    _nmc=next(j for j,c in enumerate(_cols) if "PROVIDER NAME" in c.upper())
    _bk={"levy":[],"nonlevy":[],"other":[]}
    for j,c in enumerate(_cols):
        _b=pf_classify(c)
        if _b: _bk[_b].append(j)
    _nat={b:{a:{"levy":0.0,"nonlevy":0.0,"other":0.0} for a in (ENG,NE,TV)} for b in BASES}
    _prov={b:[] for b in BASES}
    _matched=0.0; _tot=0.0
    for _,r in _raw.iloc[_hi+1:].iterrows():
        u=str(r.iloc[_ukc]).strip()
        if not u.replace(".0","").isdigit():
            try: u=str(int(float(u)))
            except: continue
        lv=sum(pf_num(r.iloc[j]) for j in _bk["levy"]); nl=sum(pf_num(r.iloc[j]) for j in _bk["nonlevy"]); ot=sum(pf_num(r.iloc[j]) for j in _bk["other"])
        tt=lv+nl+ot; _tot+=tt
        if OF_REG.get(u) is not None: _matched+=tt
        nme=OF_NM.get(u) or str(r.iloc[_nmc]).strip()
        for b in BASES:
            reg,la=pf_rla(u,b)
            _nat[b][ENG]["levy"]+=lv; _nat[b][ENG]["nonlevy"]+=nl; _nat[b][ENG]["other"]+=ot
            if reg==NE:
                _nat[b][NE]["levy"]+=lv; _nat[b][NE]["nonlevy"]+=nl; _nat[b][NE]["other"]+=ot
            if la in TV_LAS:
                _nat[b][TV]["levy"]+=lv; _nat[b][TV]["nonlevy"]+=nl; _nat[b][TV]["other"]+=ot
                _prov[b].append({"ukprn":u,"name":nme,"la":la,"levy":int(round(lv)),"nonlevy":int(round(nl)),"other":int(round(ot)),"total":int(round(tt))})
    for b in BASES:
        for a in (ENG,NE,TV):
            d=_nat[b][a]; sm=d["levy"]+d["nonlevy"]+d["other"]
            pf_nat[b][a][_y]={"levy":int(round(d["levy"])),"nonlevy":int(round(d["nonlevy"])),"other":int(round(d["other"])),"total":int(round(sm))}
        pf_prov[b][_y]=sorted(_prov[b],key=lambda x:-x["total"])
    pf_cov[_y]=round(_matched/_tot*100,1) if _tot else None
provider_funding={"funding_years":FY,"basis_default":"adjusted","national":pf_nat,"tv_providers":pf_prov,
  "national_hq":["10019026","10005642","10003345","10023428","10088339"],
  "ofsted_match_pct":pf_cov,"overrides":[{"ukprn":k,"region":v[0],"la":v[1]} for k,v in PF_OVERRIDE.items()]}
report.append("Provider funding %s..%s | TV %s adjusted total PND %s (registered %s)"%(FY[0],FY[-1],FY[-1],
  format(pf_nat["adjusted"][TV][FY[-1]]["total"],","),format(pf_nat["registered"][TV][FY[-1]]["total"],",")))

# ---------- assemble ----------
meta={
 "title":"Apprenticeships in Tees Valley",
 "generated":datetime.date.today().isoformat(),
 "basis":"Learner residence (where the apprentice lives).",
 "rounding":"Counts rounded to the nearest 10 by DfE; totals of rounded parts may differ slightly from rounded totals.",
 "gss":GSS,"boroughs":BOROUGHS,"tv_total":TV,"benchmarks":[NE,ENG],
 "spine_years":spine_years,"cuts_years":cuts_years,"ctx_years":ctx_years,"snapshot_year":snap,
 "latest":cuts_years[-1],
 "source":{
   "pcon_lad":{"label":"DfE, Apprenticeships 2024/25 — geography (LAD/PCON) starts, achievements, participation by age, sex, level","url":"https://explore-education-statistics.service.gov.uk/find-statistics/apprenticeships/2024-25"},
   "detailed":{"label":"DfE, Apprenticeships 2024/25 — geography detailed by sex, level, ethnicity, sector subject area","url":"https://explore-education-statistics.service.gov.uk/find-statistics/apprenticeships/2024-25"},
   "population":{"label":"DfE, Apprenticeships 2024/25 — starts/participation per 100,000 population","url":"https://explore-education-statistics.service.gov.uk/find-statistics/apprenticeships/2024-25"},
   "since2010":{"label":"DfE FE data library — apprenticeship starts since May 2010 by local authority (to 2019/20)","url":"https://www.gov.uk/government/statistical-data-sets/fe-data-library-apprenticeships"},
   "headline":{"label":"DfE, Apprenticeships 2024/25 — headline full-year by level, levy, age, provider type (national/regional)","url":"https://explore-education-statistics.service.gov.uk/find-statistics/apprenticeships/2024-25"},
   "funding":{"label":"DfE/ESFA final funded values to training providers 2018/19–2024/25 (apprenticeship levy and non-levy paid to providers), with Ofsted FE & skills provider list for region","url":"https://www.gov.uk/guidance/19-funding-allocations"}
 },
 "notes":[
   "Borough starts, achievements and participation by level, age and sex cover 2019/20 onward; before that, borough data is starts only.",
   "Ethnicity and sector subject area are a 2024/25 snapshot at borough level.",
   "Levy split, provider type and the achievement rate are published at England and North East level only.",
   "The long starts trend is learner-residence based; 2010/11–2018/19 is from the FE data library series, 2019/20 onward from the full-year release.",
   "Provider funding is from the DfE/ESFA final funded values (apprenticeship money actually paid to each provider), 2018/19 onward. DfE's 2017/18 file leaves out levy payments, so that year is not comparable. 'nonlevy' covers both procured non-levy contracts and non-levy funding through the apprenticeship service; 'other' is carry-in from earlier starts. It is provider-identity, not learner geography: Tees Valley and North East here mean providers based in that area, not apprenticeship money for residents there.",
   "Provider region uses the Ofsted FE & skills provider list (registered location). The Local-view basis additionally counts TTE Training, Redcar & Cleveland College and Cleveland Youth Association as Tees Valley. Providers absent from the current list (closed/merged) carry no region, so early-year North East and Tees Valley totals are slight undercounts (see ofsted_match_pct)."
 ]
}
out={"meta":meta,"starts_trend":start_trend,"headline":headline,"by_level":by_level,
     "by_age":by_age,"by_sex":by_sex,"per_capita":per_capita,"ethnicity":ethnicity,"ssa":ssa,
     "context":{"levy":levy,"provider":provider,"achievement_rate":ach_rate,"vacancies":vacancies},
     "provider_funding":provider_funding}
os.makedirs(os.path.dirname(OUT),exist_ok=True)
with open(OUT,"w") as f: json.dump(out,f,indent=1,ensure_ascii=False)

print("=== BUILD VALIDATION ===")
for r in report: print(" -",r)
print("\nLatest year (%s) starts / achievements / participation:"%cuts_years[-1])
for a in AREAS:
    h=headline[a][cuts_years[-1]]
    print(f"  {a:20} starts={h['starts']}  ach={h['achievements']}  part={h['participation']}")
print("\nSplice check 2018/19->2019/20 TV starts:", start_trend[TV].get("2018/19"), "->", start_trend[TV].get("2019/20"))
print("2015/16 TV starts (manifest cross-check ~9,930):", start_trend[TV].get("2015/16"))
print("\nLatest by level (Tees Valley %s):"%cuts_years[-1], by_level[TV][cuts_years[-1]])
print("Ethnicity keys (Middlesbrough):", list(ethnicity["Middlesbrough"].keys()))
print("SSA count (Tees Valley):", len(ssa[TV]), "| top:", sorted(ssa[TV].items(), key=lambda kv:-(kv[1] or 0))[:4])
print("Context levy England latest:", levy[ENG].get(ctx_years[-1]))
print("Achievement rate England (latest):", (ach_rate[ENG].get(sorted(ach_rate[ENG])[-1]) if ach_rate[ENG] else None), "across", (sorted(ach_rate[ENG])[0]+".."+sorted(ach_rate[ENG])[-1] if ach_rate[ENG] else "-"))
print("Vacancies/adverts England (latest):", (vacancies[ENG].get(sorted(vacancies[ENG])[-1]) if vacancies[ENG] else None))
print("\nJSON written:", OUT, "(%d KB)"%(os.path.getsize(OUT)//1024))

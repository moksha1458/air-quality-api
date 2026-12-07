"""Server-side, conservative Indian AQI calculator for the project's six pollutants.

Finite CPCB bands match the supplied browser calculator. This is not an official
CPCB feed. No extrapolation beyond the finite breakpoints or fabricated samples.
"""
import math
import re
from datetime import datetime, timedelta, timezone

AQI_VERSION = "1.0.0"
BREAKPOINTS = {
    'PM2.5': [(0,30,0,50),(31,60,51,100),(61,90,101,200),(91,120,201,300),(121,250,301,400)],
    'PM10': [(0,50,0,50),(51,100,51,100),(101,250,101,200),(251,350,201,300),(351,430,301,400)],
    'NO2': [(0,40,0,50),(41,80,51,100),(81,180,101,200),(181,280,201,300),(281,400,301,400)],
    'SO2': [(0,40,0,50),(41,80,51,100),(81,380,101,200),(381,800,201,300),(801,1600,301,400)],
    'O3': [(0,50,0,50),(51,100,51,100),(101,168,101,200),(169,208,201,300),(209,748,301,400)],
    'CO': [(0,1,0,50),(1,2,51,100),(2,10,101,200),(10,17,201,300),(17,34,301,400)],
}
BANDS = [(50,'Good'),(100,'Satisfactory'),(200,'Moderately polluted'),(300,'Poor'),(400,'Very Poor'),(500,'Severe')]
OBS_SOURCE = 'CPCB breakpoint methodology applied to OpenAQ hourly monitoring observations (not an official CPCB feed)'


def finite(value):
    if value is None or isinstance(value, bool) or value == '':
        return None
    try:
        value = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return value if math.isfinite(value) and value >= 0 else None


def timestamp(value):
    try:
        result = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return result.astimezone(timezone.utc) if result.tzinfo is not None else None
    except (TypeError, ValueError, OverflowError):
        return None


def period_hours(pollutant):
    return 8 if pollutant in ('CO','O3') else 24


def canonical_unit(pollutant):
    return 'mg/m³' if pollutant == 'CO' else 'µg/m³'


def convert_units(pollutant, value, unit):
    value = finite(value)
    if value is None or pollutant not in BREAKPOINTS:
        return None
    u = re.sub(r'\s+', '', str(unit or '').lower().replace('μ','u').replace('µ','u').replace('³','3').replace('^',''))
    u = re.sub('micrograms?', 'ug', u)
    u = re.sub('milligrams?', 'mg', u)
    if u in ('ug/m3','ugm-3','ugm3'):
        return value / 1000 if pollutant == 'CO' else value
    if u in ('mg/m3','mgm-3','mgm3'):
        return finite(value * (1 if pollutant == 'CO' else 1000))
    return None


def sub_index(pollutant, concentration):
    rows = BREAKPOINTS.get(pollutant)
    concentration = finite(concentration)
    if not rows or concentration is None:
        return {'valid': False, 'reason': 'Invalid concentration or unsupported pollutant.'}
    if concentration > rows[-1][1]:
        return {'valid': False, 'outOfRange': True, 'reason': f'{pollutant} exceeds the finite breakpoint range; exact AQI is not estimated.'}
    c = concentration if pollutant == 'CO' else math.floor(concentration + 0.5)
    for lo, hi, ilo, ihi in rows:
        if lo <= c <= hi:
            index = math.floor(ilo + (ihi-ilo)*(c-lo)/(hi-lo) + 0.5)
            return {'valid': True, 'value': index, 'concentration': c, 'unroundedConcentration': concentration,
                    'unit': canonical_unit(pollutant), 'breakpoint': {'low':lo,'high':hi}, 'aqiRange':{'low':ilo,'high':ihi}}
    return {'valid': False, 'reason': 'Concentration falls outside a published breakpoint interval.'}


def pollutant_average(measurement, reference_time):
    pollutant = measurement.get('pollutant')
    period = period_hours(pollutant)
    start = reference_time - timedelta(hours=24)
    by_hour = {}
    for sample in measurement.get('hourly_values') or []:
        if not isinstance(sample, dict):
            continue
        stamp = timestamp(sample.get('timestamp'))
        value = finite(sample.get('value'))
        count = sample.get('observed_count')
        if stamp is None or not start < stamp <= reference_time or value is None:
            continue
        if count is not None and (finite(count) is None or finite(count) == 0):
            continue
        hour = stamp.replace(minute=0,second=0,microsecond=0)
        if hour not in by_hour or stamp >= by_hour[hour][0]:
            by_hour[hour] = (stamp,value)
    # The project's original minimum is 16 distinct valid hours in 24 hours.
    # For 8-hour gases additionally require the latest eight hourly slots.
    ordered = sorted(by_hour.values())
    detail = {'validHourCount': len(ordered), 'averagingPeriodHours': period}
    if len(ordered) < 16:
        return {**detail,'valid':False,'reason':f'Only {len(ordered)} valid hourly observations; at least 16 are required.'}
    selected = ordered
    if period == 8:
        end = reference_time.replace(minute=0,second=0,microsecond=0)
        slots = [end - timedelta(hours=i) for i in range(7,-1,-1)]
        if not all(h in by_hour for h in slots):
            return {**detail,'valid':False,'reason':'The latest eight hourly slots are not all available.'}
        selected = [by_hour[h] for h in slots]
    average = sum(v/len(selected) for _,v in selected)
    concentration = convert_units(pollutant, average, measurement.get('unit'))
    if concentration is None:
        return {**detail,'valid':False,'reason':f"Unit '{measurement.get('unit') or 'not supplied'}' cannot be converted to the CPCB unit."}
    return {**detail,'valid':True,'concentration':concentration,'averageRaw':average,'unit':canonical_unit(pollutant),
            'samplesUsed':len(selected),'periodStart':selected[0][0].isoformat(),'periodEnd':selected[-1][0].isoformat()}


def aggregate(detail, source, kind):
    # A pollutant is counted once, even if multiple sensors measure it.
    by_pollutant = {}
    for row in detail:
        p = row['pollutant']
        old = by_pollutant.get(p)
        rank = (bool(row.get('outOfRange')),bool(row.get('valid')),row.get('validHourCount',0),row.get('value',-1))
        old_rank = (bool(old.get('outOfRange')),bool(old.get('valid')),old.get('validHourCount',0),old.get('value',-1)) if old else None
        if old is None or rank > old_rank:
            by_pollutant[p] = row
    rows = list(by_pollutant.values())
    valid = [r for r in rows if r.get('valid')]
    base = {'available':False,'value':None,'category':None,'dominantPollutant':None,
            'subIndices':rows,'pollutantsUsed':len(valid),'source':source,'data_kind':kind,'aqi_version':AQI_VERSION,
            'official_cpcb_feed':False}
    severe = next((r for r in rows if r.get('outOfRange')), None)
    if severe:
        return {**base,'reason':severe['reason'],'above_finite_breakpoints':True}
    if len(valid) < 3:
        return {**base,'reason':f'At least three valid pollutant sub-indices are required; {len(valid)} are available.'}
    if not any(r['pollutant'] in ('PM2.5','PM10') for r in valid):
        return {**base,'reason':'At least one valid PM2.5 or PM10 sub-index is required.'}
    top = max(valid,key=lambda r:r['value'])
    return {**base,'available':True,'value':top['value'],'category':next(label for maximum,label in BANDS if top['value'] <= maximum),
            'dominantPollutant':top['pollutant'],'reason':None}


def calculate_observed(payload):
    reference = timestamp(payload.get('retrieved_at')) or datetime.now(timezone.utc)
    detail = []
    for measurement in payload.get('measurements') or []:
        p = measurement.get('pollutant')
        if p not in BREAKPOINTS:
            continue
        average = pollutant_average(measurement, reference)
        index = sub_index(p, average['concentration']) if average['valid'] else {}
        detail.append({'pollutant':p,**average,**index})
    result = aggregate(detail, OBS_SOURCE, 'station_observation_aqi')
    if not detail and payload.get('reason'):
        result['reason'] = payload['reason']
    return {**result,'referenceTime':reference.isoformat(),'station':payload.get('station'),
            'averagingNote':'24-hour window; latest eight hourly slots for CO/O3; conservative 16 distinct valid hours per pollutant.'}


def calculate_concentrations(rows, *, kind='user_supplied_aqi_estimate'):
    """Calculate from caller-supplied averaged concentrations, never live AQI."""
    detail = []
    for row in rows:
        p = row['pollutant'].strip().upper()
        concentration = convert_units(p, row.get('concentration'), row.get('unit'))
        if p not in BREAKPOINTS or concentration is None:
            index = {'valid':False,'reason':'Unsupported pollutant, concentration or unit.'}
        elif row.get('averaging_period_hours') != period_hours(p):
            index = {'valid':False,'reason':f'{p} requires {period_hours(p)}-hour averaged concentration.'}
        else:
            index = sub_index(p, concentration)
        detail.append({'pollutant':p,'averagingPeriodHours':row.get('averaging_period_hours'),**index})
    source = 'CPCB finite breakpoints applied to supplied averaged concentrations; observation coverage not verified'
    if kind == 'derived_model_aqi_estimate':
        source = 'CPCB finite breakpoints applied to trained pollutant forecasts; not a validated AQI forecast or live reading'
    return aggregate(detail,source,kind)

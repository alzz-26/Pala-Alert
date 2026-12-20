import React, { useState } from 'react';
import {
  ResponsiveContainer,
  ComposedChart,
  Line,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ReferenceLine,
  Legend,
} from 'recharts';

export default function ValidationChart({ validation }) {
  const [selectedId, setSelectedId] = useState('jalandhar');

  if (!validation || !validation.locations || validation.locations.length === 0) {
    return (
      <div className="bg-white border border-slate-200 rounded-xl p-8 text-center text-sm text-slate-500">
        Loading January 2023 Open-Meteo historical validation data...
      </div>
    );
  }

  const location =
    validation.locations.find((l) => l.id === selectedId) || validation.locations[0];

  const chartData = location.nights.map((n) => ({
    day: n.target_date.slice(5),
    airMin: n.tmin_air_c,
    groundMin: n.ground_min_c,
    frostBar: n.risk_level === 'HIGH' ? 1 : 0,
    cloud: n.cloud_cover_pct,
    wind: n.wind_speed_kmh,
    risk: n.risk_level,
    missedBy4c: n.caught_only_by_pala_alert,
  }));

  const stats = location.stats;

  return (
    <div className="space-y-4">
      <div className="bg-slate-900 text-white rounded-xl p-5 shadow-sm flex flex-wrap items-center justify-between gap-4">
        <div>
          <span className="text-[11px] font-bold uppercase tracking-wider text-sky-400">
            Real Historical Validation · Open-Meteo ERA5 Archive
          </span>
          <h2 className="text-lg font-bold mt-1">
            January 2023 Punjab &amp; Rajasthan Frost Wave Backtest
          </h2>
          <p className="text-xs text-slate-300 mt-1 max-w-2xl">
            In January 2023, ground frost destroyed up to 80% of potato crops in Punjab and 25% of sown
            mustard in Rajasthan. Below is our exact radiative frost rule evaluated across all 31 nights
            of Jan 2023—catching clear-sky frost even above 4°C while avoiding cloudy false alarms.
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          {validation.locations.map((loc) => (
            <button
              key={loc.id}
              type="button"
              onClick={() => setSelectedId(loc.id)}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition cursor-pointer ${
                loc.id === location.id
                  ? 'bg-sky-500 text-white'
                  : 'bg-slate-800 text-slate-300 hover:bg-slate-700'
              }`}
            >
              {loc.name.split(',')[0]} ({loc.crop})
              {loc.id === 'hoshiarpur' ? ' · Neighbor' : ''}
            </button>
          ))}
        </div>
      </div>

      {/* Stat strip */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <div className="bg-white border border-slate-200 rounded-xl p-4">
          <div className="text-xs text-slate-500">HIGH Frost Nights Flagged</div>
          <div className="text-2xl font-bold text-red-600 mt-1">{stats.high_risk_nights}</div>
          <div className="text-[11px] text-slate-500 mt-0.5">Surgical alerts (vs {stats.naive_4c_alerts} from 4°C SMS)</div>
        </div>
        <div className="bg-white border border-slate-200 rounded-xl p-4">
          <div className="text-xs text-slate-500">Coldest Night</div>
          <div className="text-2xl font-bold text-slate-900 mt-1">{stats.coldest_night.slice(5)}</div>
          <div className="text-[11px] text-slate-500 mt-0.5">
            2m Air {stats.coldest_air_c}°C → Ground {stats.coldest_ground_c}°C
          </div>
        </div>
        <div className="bg-white border border-slate-200 rounded-xl p-4">
          <div className="text-xs text-slate-500">Missed by 4°C Rule, Caught by Pala</div>
          <div className="text-2xl font-bold text-indigo-600 mt-1">
            {stats.missed_by_4c_caught_by_pala}
          </div>
          <div className="text-[11px] text-slate-500 mt-0.5">
            {location.id === 'hoshiarpur'
              ? 'Jan 16: Air 4.5°C, clear/calm → Ground 0.0°C'
              : 'Clear radiative nights above 4°C air'}
          </div>
        </div>
        <div className="bg-white border border-slate-200 rounded-xl p-4">
          <div className="text-xs text-slate-500">Cloudy False Alarms Avoided</div>
          <div className="text-2xl font-bold text-emerald-600 mt-1">
            {Math.max(0, stats.naive_4c_alerts - stats.high_risk_nights)}
          </div>
          <div className="text-[11px] text-slate-500 mt-0.5">Overcast/windy nights prevented alert fatigue</div>
        </div>
      </div>

      {/* Main Chart */}
      <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
          <h3 className="text-sm font-bold text-slate-900">
            {location.name} ({location.crop}) — Jan 1 to Jan 31, 2023 Overnight Minimums (°C)
          </h3>
          <span className="text-xs text-slate-500">
            {location.id === 'hoshiarpur'
              ? 'Doaba neighbor (~35 km from Jalandhar) included in backtest — Jan 16 air stayed 4.5°C while ground hit 0.0°C'
              : 'Dashed lines: 4°C naive SMS threshold vs 0°C leaf freezing point'}
          </span>
        </div>

        <div className="w-full h-[360px]">
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={chartData} margin={{ top: 10, right: 20, left: 0, bottom: 5 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
              <XAxis dataKey="day" tick={{ fontSize: 11 }} />
              <YAxis
                unit="°C"
                domain={[-4, 14]}
                ticks={[-4, -2, 0, 2, 4, 6, 8, 10, 12, 14]}
                tick={{ fontSize: 11 }}
              />
              <Tooltip
                formatter={(val, name, item) => {
                  const key = item?.dataKey;
                  if (key === 'frostBar') {
                    return [val ? 'HIGH RISK' : 'Safe', 'Pala Alert'];
                  }
                  if (key === 'airMin') {
                    return [`${val}°C`, '2m Air Min'];
                  }
                  if (key === 'groundMin') {
                    return [`${val}°C`, 'Est. Ground/Leaf Min'];
                  }
                  return [val, name];
                }}
              />
              <Legend wrapperStyle={{ fontSize: '12px' }} />
              <ReferenceLine y={4} stroke="#f59e0b" strokeDasharray="5 5" label={{ value: '4°C SMS Rule', position: 'insideTopRight', fontSize: 11, fill: '#b45309' }} />
              <ReferenceLine y={0} stroke="#dc2626" strokeDasharray="4 4" label={{ value: '0°C Frost Line', position: 'insideBottomRight', fontSize: 11, fill: '#b91c1c' }} />
              <Bar dataKey="frostBar" name="HIGH Risk Night" fill="#e11d48" fillOpacity={0.35} barSize={14} />
              <Line type="monotone" dataKey="airMin" name="2m Air Min (°C)" stroke="#64748b" strokeWidth={2} dot={{ r: 2.5 }} />
              <Line type="monotone" dataKey="groundMin" name="Est. Ground/Leaf Min (°C)" stroke="#dc2626" strokeWidth={2.5} dot={{ r: 3 }} />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      </div>
    </div>
  );
}

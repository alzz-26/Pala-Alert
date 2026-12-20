import React from 'react';
import { CloudSnow, Play, Sun, RefreshCw, Clock, History, Lock, ShieldCheck } from 'lucide-react';

export default function ControlBar({
  mode,
  setMode,
  waitSeconds,
  setWaitSeconds,
  runningScore,
  runningCheckin,
  onRunScoring,
  onRunCheckin,
  onRefresh,
  activeDate,
  canManage = false,
  onRequestUnlock,
  loading = false,
}) {
  return (
    <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm flex flex-wrap items-center justify-between gap-4">
      <div className="flex flex-wrap items-center gap-3">
        {canManage ? (
          <>
            <div className="inline-flex rounded-lg border border-slate-200 bg-slate-100 p-1">
              <button
                type="button"
                onClick={() => setMode('replay')}
                className={`px-3 py-1.5 rounded-md text-xs font-semibold flex items-center gap-1.5 transition cursor-pointer ${
                  mode === 'replay'
                    ? 'bg-slate-900 text-white shadow-sm'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                <History className="w-3.5 h-3.5" />
                Replay: Jan 16, 2023 Frost
              </button>
              <button
                type="button"
                onClick={() => setMode('live')}
                className={`px-3 py-1.5 rounded-md text-xs font-semibold flex items-center gap-1.5 transition cursor-pointer ${
                  mode === 'live'
                    ? 'bg-sky-600 text-white shadow-sm'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                <CloudSnow className="w-3.5 h-3.5" />
                Live Tonight (Open-Meteo)
              </button>
            </div>

            <label className="flex items-center gap-2 text-xs font-medium text-slate-600 bg-slate-50 border border-slate-200 rounded-lg px-3 py-1.5">
              <Clock className="w-3.5 h-3.5 text-slate-400" />
              <span>Step Timeout:</span>
              <select
                value={waitSeconds}
                onChange={(e) => setWaitSeconds(Number(e.target.value))}
                className="bg-transparent font-semibold text-slate-900 focus:outline-none cursor-pointer"
              >
                <option value={15}>15s (Demo)</option>
                <option value={30}>30s (Demo)</option>
                <option value={60}>1m</option>
                <option value={900}>15m (Prod)</option>
              </select>
            </label>
          </>
        ) : (
          <div className="inline-flex items-center gap-2 text-xs font-medium text-slate-700 bg-slate-100 border border-slate-200 rounded-lg px-3 py-1.5">
            <ShieldCheck className="w-4 h-4 text-emerald-600 shrink-0" />
            <span>
              <strong>Public View-Only Mode</strong> — alert triggers &amp; phone numbers are protected by
              server-side Admin Key auth.
            </span>
          </div>
        )}

        {activeDate && (
          <span className="text-xs font-medium text-slate-500 bg-slate-100 px-2.5 py-1.5 rounded-lg">
            Active night: <strong className="text-slate-800">{activeDate}</strong>
          </span>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-2.5">
        {canManage ? (
          <>
            <button
              type="button"
              onClick={onRunScoring}
              disabled={runningScore}
              className="px-4 py-2 rounded-lg bg-red-600 hover:bg-red-700 disabled:opacity-60 text-white text-xs font-semibold flex items-center gap-2 shadow-sm transition cursor-pointer"
            >
              <Play className="w-3.5 h-3.5 fill-current" />
              {runningScore ? 'Scoring & Starting Calls...' : 'Run 6 PM Frost Alert'}
            </button>

            <button
              type="button"
              onClick={onRunCheckin}
              disabled={runningCheckin}
              className="px-3.5 py-2 rounded-lg bg-amber-500 hover:bg-amber-600 disabled:opacity-60 text-white text-xs font-semibold flex items-center gap-1.5 shadow-sm transition cursor-pointer"
            >
              <Sun className="w-3.5 h-3.5" />
              {runningCheckin ? 'Placing 7 AM Calls...' : 'Trigger 7 AM Check-in'}
            </button>
          </>
        ) : (
          !loading && (
            <button
              type="button"
              onClick={onRequestUnlock}
              className="px-3.5 py-2 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold flex items-center gap-1.5 shadow-sm transition cursor-pointer"
            >
              <Lock className="w-3.5 h-3.5 text-amber-400" />
              Unlock Admin to Run Calls
            </button>
          )
        )}

        <button
          type="button"
          onClick={onRefresh}
          title="Refresh dashboard"
          className="p-2 rounded-lg border border-slate-200 hover:bg-slate-100 text-slate-600 transition cursor-pointer"
        >
          <RefreshCw className="w-4 h-4" />
        </button>
      </div>
    </div>
  );
}

import React, { useState } from 'react';
import {
  CheckCircle2,
  PhoneCall,
  AlertTriangle,
  Users,
  Megaphone,
  Clock,
  ShieldCheck,
} from 'lucide-react';

const STAGES = [
  { key: 'farmer_attempt_1', label: '1. Farmer', icon: PhoneCall },
  { key: 'farmer_attempt_2', label: '2. Retry', icon: Clock },
  { key: 'family_member', label: '3. Family', icon: Users },
  { key: 'loudspeaker_relay', label: '4. Loudspeaker', icon: Megaphone },
];

const STAGE_ORDER = {
  farmer_attempt_1: 1,
  farmer_attempt_2: 2,
  family_member: 3,
  loudspeaker_relay: 4,
  unreached: 5,
};

function statusBadge(alert) {
  switch (alert.status) {
    case 'CONFIRMED':
      return 'bg-emerald-100 text-emerald-800 border-emerald-200';
    case 'UNREACHED':
      return 'bg-red-100 text-red-900 border-red-300';
    case 'ESCALATING':
      return 'bg-amber-100 text-amber-900 border-amber-300';
    case 'CALLING':
      return 'bg-amber-50 text-amber-800 border-amber-200';
    case 'SAFE':
      return 'bg-sky-50 text-sky-800 border-sky-200';
    default:
      return 'bg-slate-100 text-slate-700 border-slate-200';
  }
}

export default function EscalationBoard({
  alerts,
  reports,
  canManage = false,
  onOpenPhone,
  onQuickConfirm,
  onQuickCheckin,
}) {
  const [districtFilter, setDistrictFilter] = useState('ALL');
  const [statusFilter, setStatusFilter] = useState('ALL');

  const districts = ['ALL', ...Array.from(new Set(alerts.map((a) => a.district)))];
  const reportByFarmer = new Map(reports.map((r) => [r.farmerId, r]));

  const filtered = alerts.filter((a) => {
    if (districtFilter !== 'ALL' && a.district !== districtFilter) return false;
    if (statusFilter === 'ACTIVE' && !['CALLING', 'ESCALATING', 'PENDING_CALL'].includes(a.status)) {
      return false;
    }
    if (statusFilter === 'CONFIRMED' && a.status !== 'CONFIRMED') return false;
    if (statusFilter === 'UNREACHED' && a.status !== 'UNREACHED') return false;
    return true;
  });

  return (
    <div className="bg-white border border-slate-200 rounded-xl shadow-sm flex flex-col overflow-hidden">
      <div className="px-4 py-3 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-bold text-slate-900">Step Functions Escalation Ladder</h2>
          <p className="text-xs text-slate-500">
            Live confirmation state across Farmer → Retry → Family → Gurdwara/Temple Relay
          </p>
        </div>

        <div className="flex items-center gap-2">
          <select
            value={districtFilter}
            onChange={(e) => setDistrictFilter(e.target.value)}
            className="text-xs border border-slate-200 rounded-lg px-2.5 py-1.5 bg-slate-50 font-medium text-slate-700"
          >
            {districts.map((d) => (
              <option key={d} value={d}>
                {d === 'ALL' ? 'All Districts' : d}
              </option>
            ))}
          </select>

          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="text-xs border border-slate-200 rounded-lg px-2.5 py-1.5 bg-slate-50 font-medium text-slate-700"
          >
            <option value="ALL">All Statuses</option>
            <option value="ACTIVE">Calling / Escalating</option>
            <option value="CONFIRMED">Confirmed</option>
            <option value="UNREACHED">Unreached</option>
          </select>
        </div>
      </div>

      <div className="divide-y divide-slate-100 max-h-[460px] overflow-y-auto">
        {filtered.length === 0 && reports.length > 0 ? (
          reports.map((report) => {
            const hasReported = typeof report.frostObserved === 'boolean';
            const isCallingCheckin = report.status === 'CALLING_CHECKIN' && !hasReported;
            return (
              <div key={`${report.farmerId}-${report.date}`} className="p-3.5 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="font-bold text-sm text-slate-900">{report.farmerName}</span>
                    <span className="text-xs text-slate-500">
                      {report.village}
                      {report.district ? `, ${report.district}` : ''}
                    </span>
                    <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-amber-50 text-amber-800 border border-amber-200">
                      7 AM Check-in · {report.date}
                    </span>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  {isCallingCheckin && (
                    <>
                      <span className="px-2 py-0.5 rounded font-semibold text-[11px] bg-amber-100 text-amber-900 border border-amber-300 animate-pulse">
                        7 AM Check-in Ringing...
                      </span>
                      {canManage && onQuickCheckin && (
                        <>
                          <button
                            type="button"
                            onClick={() => onQuickCheckin(report, '1')}
                            className="text-[11px] font-semibold px-2 py-0.5 rounded bg-red-600 hover:bg-red-700 text-white cursor-pointer"
                          >
                            Frost: Yes (1)
                          </button>
                          <button
                            type="button"
                            onClick={() => onQuickCheckin(report, '2')}
                            className="text-[11px] font-semibold px-2 py-0.5 rounded bg-emerald-600 hover:bg-emerald-700 text-white cursor-pointer"
                          >
                            No Frost (2)
                          </button>
                        </>
                      )}
                    </>
                  )}
                  {hasReported && (
                    <span
                      className={`px-2 py-0.5 rounded font-semibold text-[11px] ${
                        report.frostObserved
                          ? 'bg-red-100 text-red-800 border border-red-200'
                          : 'bg-emerald-100 text-emerald-800 border border-emerald-200'
                      }`}
                    >
                      7 AM Report: {report.frostObserved ? 'Frost Hit (Yes)' : 'No Frost'}
                    </span>
                  )}
                </div>
              </div>
            );
          })
        ) : filtered.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-500">
            No alerts yet for this filter. Click <strong>Run 6 PM Frost Alert</strong> above to score fields
            and start the escalation ladder.
          </div>
        ) : (
          filtered.map((alert) => {
            const currentOrd = STAGE_ORDER[alert.currentStage] || 0;
            const confirmedOrd = STAGE_ORDER[alert.confirmedStage] || 0;
            const report = reportByFarmer.get(alert.farmerId);
            const isRinging = alert.status === 'CALLING' || alert.status === 'ESCALATING';

            return (
              <div key={alert.alertId} className="p-3.5 hover:bg-slate-50/70 transition">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-bold text-sm text-slate-900">{alert.farmerName}</span>
                      <span className="text-xs text-slate-500">
                        {alert.village}, {alert.district}
                      </span>
                      <span className="text-[11px] uppercase tracking-wide font-semibold px-2 py-0.5 rounded bg-slate-100 text-slate-700">
                        {alert.crop} · {alert.language}
                      </span>
                      <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-sky-50 text-sky-800 border border-sky-200">
                        6 PM {alert.mode === 'replay' ? 'Replay' : 'Live'} · {alert.date}
                      </span>
                      {alert.caughtOnlyByPala && (
                        <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-indigo-100 text-indigo-800">
                          Missed by 4°C SMS!
                        </span>
                      )}
                    </div>
                    <div className="text-xs text-slate-600 mt-1">
                      2m Air: <strong>{alert.tminAirC}°C</strong> → Est. Ground:{' '}
                      <strong className={alert.groundMinC <= 0.5 ? 'text-red-700' : 'text-slate-900'}>
                        {alert.groundMinC}°C
                      </strong>{' '}
                      <span className="text-slate-400">
                        (Cloud {alert.cloudCoverPct}%, Wind {alert.windSpeedKmh} km/h)
                      </span>
                    </div>
                  </div>

                  <div className="flex items-center gap-2">
                    <span
                      className={`text-[11px] font-bold px-2.5 py-1 rounded-full border ${statusBadge(alert)}`}
                    >
                      {alert.status}
                    </span>

                    {isRinging && (
                      <>
                        <button
                          type="button"
                          onClick={() => onOpenPhone(alert.alertId)}
                          className="text-xs font-semibold px-2.5 py-1 rounded-lg bg-amber-500 hover:bg-amber-600 text-white cursor-pointer"
                        >
                          Open Phone
                        </button>
                        {canManage && (
                          <button
                            type="button"
                            onClick={() => onQuickConfirm(alert)}
                            className="text-xs font-semibold px-2.5 py-1 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white cursor-pointer"
                          >
                            Press 1
                          </button>
                        )}
                      </>
                    )}
                  </div>
                </div>

                {alert.riskLevel !== 'LOW' && (
                  <div className="grid grid-cols-4 gap-1.5 mt-3">
                    {STAGES.map((st, idx) => {
                      const stepNum = idx + 1;
                      const Icon = st.icon;
                      let pillClass = 'bg-slate-50 border-slate-200 text-slate-400';

                      if (alert.status === 'CONFIRMED' && confirmedOrd === stepNum) {
                        pillClass = 'bg-emerald-50 border-emerald-400 text-emerald-800 font-semibold';
                      } else if (alert.status === 'CONFIRMED' && stepNum < confirmedOrd) {
                        pillClass = 'bg-slate-100 border-slate-200 text-slate-500 line-through';
                      } else if (isRinging && currentOrd === stepNum) {
                        pillClass = 'bg-amber-50 border-amber-400 text-amber-900 font-semibold ring-pulse';
                      } else if (
                        (isRinging && stepNum < currentOrd) ||
                        alert.status === 'UNREACHED'
                      ) {
                        pillClass = 'bg-red-50 border-red-200 text-red-700';
                      }

                      return (
                        <div
                          key={st.key}
                          className={`border rounded-lg px-2 py-1.5 text-[11px] flex items-center gap-1.5 truncate ${pillClass}`}
                        >
                          {alert.status === 'CONFIRMED' && confirmedOrd === stepNum ? (
                            <CheckCircle2 className="w-3.5 h-3.5 shrink-0 text-emerald-600" />
                          ) : alert.status === 'UNREACHED' ? (
                            <AlertTriangle className="w-3.5 h-3.5 shrink-0 text-red-600" />
                          ) : (
                            <Icon className="w-3.5 h-3.5 shrink-0" />
                          )}
                          <span className="truncate">{st.label}</span>
                        </div>
                      );
                    })}
                  </div>
                )}

                <div className="flex flex-wrap items-center justify-between gap-2 mt-2 text-[11px] text-slate-500">
                  <div>
                    {alert.status === 'CONFIRMED' && (
                      <span className="text-emerald-700 font-medium inline-flex items-center gap-1">
                        <ShieldCheck className="w-3.5 h-3.5" />
                        Confirmed by {alert.confirmedBy} ({alert.confirmedStage})
                      </span>
                    )}
                    {isRinging && (
                      <span className="text-amber-800 font-medium">
                        Calling {alert.activeTargetName} ({alert.activeTargetPhone}) via{' '}
                        {alert.activeProvider || 'twilio'}
                      </span>
                    )}
                    {alert.status === 'UNREACHED' && (
                      <span className="text-red-800 font-semibold">
                        All 4 escalation steps unanswered — flagged for local field coordinator.
                      </span>
                    )}
                  </div>

                  {report && typeof report.frostObserved === 'boolean' && (
                    <span
                      className={`px-2 py-0.5 rounded font-semibold border ${
                        report.frostObserved
                          ? 'bg-red-100 text-red-800 border-red-200'
                          : 'bg-emerald-100 text-emerald-800 border-emerald-200'
                      }`}
                    >
                      7 AM Report: {report.frostObserved ? 'Frost Hit (Yes)' : 'No Frost'}
                    </span>
                  )}

                  {report && typeof report.frostObserved !== 'boolean' && report.status === 'CALLING_CHECKIN' && (
                    <div className="flex items-center gap-1.5 flex-wrap">
                      <span className="px-2 py-0.5 rounded font-semibold bg-amber-100 text-amber-900 border border-amber-300 animate-pulse">
                        7 AM Check-in Ringing...
                      </span>
                      {canManage && onQuickCheckin && (
                        <>
                          <button
                            type="button"
                            onClick={() => onQuickCheckin(report, '1')}
                            className="text-[11px] font-semibold px-2 py-0.5 rounded bg-red-600 hover:bg-red-700 text-white cursor-pointer"
                          >
                            Frost: Yes (1)
                          </button>
                          <button
                            type="button"
                            onClick={() => onQuickCheckin(report, '2')}
                            className="text-[11px] font-semibold px-2 py-0.5 rounded bg-emerald-600 hover:bg-emerald-700 text-white cursor-pointer"
                          >
                            No Frost (2)
                          </button>
                        </>
                      )}
                    </div>
                  )}
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}

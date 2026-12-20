import React, { useCallback, useEffect, useState } from 'react';
import {
  Snowflake,
  MapPin,
  Smartphone,
  BarChart3,
  Users,
  AlertTriangle,
  CheckCircle2,
  PhoneCall,
  Radio,
  Lock,
  Unlock,
} from 'lucide-react';
import {
  createFarmer,
  fetchDashboard,
  fetchSimulatorInbox,
  fetchValidation,
  getAdminKey,
  getApiBase,
  resetDemoState,
  runFrostScoring,
  runMorningCheckin,
  sendDtmfPress,
  setAdminKey,
  updateFarmer,
} from './api.js';
import ControlBar from './components/ControlBar.jsx';
import RiskMap from './components/RiskMap.jsx';
import EscalationBoard from './components/EscalationBoard.jsx';
import PhoneSimulator from './components/PhoneSimulator.jsx';
import ValidationChart from './components/ValidationChart.jsx';
import FarmersManager from './components/FarmersManager.jsx';

export default function App() {
  const [tab, setTab] = useState('dashboard');
  const [mode, setMode] = useState('replay');
  const [waitSeconds, setWaitSeconds] = useState(60);
  const [dashboard, setDashboard] = useState({
    auth: {
      adminRequired: true,
      adminAuthenticated: false,
      voiceProvider: 'simulator',
    },
    summary: {
      totalFarmers: 0,
      activeDate: '',
      highRisk: 0,
      confirmed: 0,
      escalating: 0,
      unreached: 0,
      morningFrostYes: 0,
      morningFrostNo: 0,
      morningPending: 0,
    },
    farmers: [],
    alerts: [],
    reports: [],
  });
  const [loading, setLoading] = useState(true);
  const [inbox, setInbox] = useState([]);
  const [validation, setValidation] = useState(null);
  const [selectedCallId, setSelectedCallId] = useState(null);
  const [runningScore, setRunningScore] = useState(false);
  const [runningCheckin, setRunningCheckin] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [statusNote, setStatusNote] = useState('');
  const [errorMsg, setErrorMsg] = useState('');
  const [showAdminPrompt, setShowAdminPrompt] = useState(false);
  const [adminInput, setAdminInput] = useState(getAdminKey());

  const loadAll = useCallback(async (dateOverride = '') => {
    try {
      const [dash, sim] = await Promise.all([fetchDashboard(dateOverride), fetchSimulatorInbox()]);
      setDashboard(dash);
      setInbox(sim.calls || []);
      setErrorMsg('');
    } catch (err) {
      setErrorMsg(
        `Cannot reach Pala Alert API at ${getApiBase()} (${err.message}). Start the local server with "py backend/local_server.py" or set VITE_API_BASE_URL.`
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAll();
    fetchValidation().then(setValidation).catch(() => {});
  }, [loadAll]);

  // Poll every 2 seconds while escalations or check-in calls are live.
  useEffect(() => {
    const hasLive =
      dashboard.summary.escalating > 0 ||
      inbox.length > 0 ||
      dashboard.summary.morningPending > 0;
    if (!hasLive) return undefined;
    const timer = setInterval(() => loadAll(dashboard.summary.activeDate), 2000);
    return () => clearInterval(timer);
  }, [dashboard.summary.escalating, dashboard.summary.morningPending, dashboard.summary.activeDate, inbox.length, loadAll]);

  const handleRunScoring = async () => {
    setRunningScore(true);
    setErrorMsg('');
    setStatusNote('');
    try {
      const res = await runFrostScoring({
        mode,
        targetDate: mode === 'replay' ? '2023-01-16' : undefined,
        waitSeconds,
        force: true,
      });
      await loadAll(res.date);
      if (res.escalationsStarted === 0) {
        setStatusNote(
          `6 PM Scoring complete for ${res.date} (${mode === 'live' ? 'Live Tonight' : 'Replay'}): 0 HIGH frost risk fields tonight (all ${res.farmersScored} fields SAFE — no calls triggered). Switch to "Replay: Jan 16, 2023 Frost" to demo live frost calls.`
        );
      } else {
        setStatusNote(
          `6 PM Frost Alert triggered for ${res.date} (${mode === 'replay' ? 'Jan 2023 Replay' : 'Live Tonight'}): ${res.highRiskCount} HIGH risk fields → ${res.escalationsStarted} Step Functions escalations started (${waitSeconds}s step timeout).`
        );
      }
    } catch (err) {
      if (err.status === 401) setShowAdminPrompt(true);
      setErrorMsg(err.message);
    } finally {
      setRunningScore(false);
    }
  };

  const handleRunCheckin = async () => {
    setRunningCheckin(true);
    setErrorMsg('');
    setStatusNote('');
    try {
      const target = dashboard.summary.activeDate || '2023-01-16';
      const res = await runMorningCheckin(target);
      await loadAll(target);
      setStatusNote(
        `7 AM Morning Check-in triggered for ${res.date}: ${res.checkinCallsPlaced} ground-truth check-in calls placed ("Press 1 for frost, 2 for no frost"). Watching live for responses...`
      );
      setTab('dashboard');
    } catch (err) {
      if (err.status === 401) setShowAdminPrompt(true);
      setErrorMsg(err.message);
    } finally {
      setRunningCheckin(false);
    }
  };

  const handleResetDemo = async () => {
    setResetting(true);
    setErrorMsg('');
    setStatusNote('');
    try {
      const res = await resetDemoState();
      await loadAll('');
      setStatusNote(
        `Demo reset complete: stopped ${res.stoppedExecutions || 0} running Step Functions escalation(s) and cleared ${res.deletedAlerts || 0} old alert(s) & ${res.deletedReports || 0} report(s). Your farmer phone numbers are preserved.`
      );
    } catch (err) {
      if (err.status === 401) setShowAdminPrompt(true);
      setErrorMsg(err.message);
    } finally {
      setResetting(false);
    }
  };

  const handleOpenPhone = (alertId) => {
    setSelectedCallId(alertId);
    setTab('phone');
  };

  const handleQuickConfirm = async (alert) => {
    try {
      await sendDtmfPress({
        alertId: alert.alertId,
        digit: '1',
        callType: 'frost',
        stage: alert.currentStage,
        responderName: alert.activeTargetName || alert.farmerName,
      });
      await loadAll(dashboard.summary.activeDate);
    } catch (err) {
      if (err.status === 401) setShowAdminPrompt(true);
      setErrorMsg(err.message);
    }
  };

  const handleQuickCheckin = async (report, digit) => {
    try {
      await sendDtmfPress({
        alertId: `${report.farmerId}#${report.date || dashboard.summary.activeDate}`,
        digit,
        callType: 'checkin',
        farmerId: report.farmerId,
        village: report.village,
        date: report.date || dashboard.summary.activeDate,
        stage: 'morning_checkin',
        responderName: report.farmerName,
      });
      await loadAll(report.date || dashboard.summary.activeDate);
    } catch (err) {
      if (err.status === 401) setShowAdminPrompt(true);
      setErrorMsg(err.message);
    }
  };

  const handlePressDigit = async (call, digit) => {
    try {
      await sendDtmfPress({
        alertId: call.alertId,
        digit,
        callType: call.callType,
        farmerId: call.farmerId,
        village: call.village,
        date: call.date || dashboard.summary.activeDate,
        stage: call.stage,
        responderName: call.targetName,
      });
      await loadAll(dashboard.summary.activeDate);
    } catch (err) {
      if (err.status === 401) setShowAdminPrompt(true);
      setErrorMsg(err.message);
    }
  };

  const handleUpdateFarmer = async (farmerId, updates) => {
    try {
      await updateFarmer(farmerId, updates);
      await loadAll(dashboard.summary.activeDate);
    } catch (err) {
      if (err.status === 401) setShowAdminPrompt(true);
      setErrorMsg(err.message);
    }
  };

  const handleCreateFarmer = async (farmer) => {
    try {
      await createFarmer(farmer);
      await loadAll(dashboard.summary.activeDate);
    } catch (err) {
      if (err.status === 401) setShowAdminPrompt(true);
      setErrorMsg(err.message);
    }
  };

  const handleSaveAdminKey = async (e) => {
    e.preventDefault();
    setAdminKey(adminInput);
    setShowAdminPrompt(false);
    await loadAll(dashboard.summary.activeDate);
  };

  const handleLockAdmin = async () => {
    setAdminKey('');
    setAdminInput('');
    await loadAll(dashboard.summary.activeDate);
  };

  const { summary } = dashboard;
  const auth = dashboard.auth || { adminRequired: false, adminAuthenticated: true, voiceProvider: 'simulator' };
  const canManage = !auth.adminRequired || auth.adminAuthenticated;

  return (
    <div className="min-h-screen flex flex-col">
      {/* Header */}
      <header className="bg-slate-950 text-white border-b border-slate-800">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 py-4 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-sky-500/20 border border-sky-400/30 flex items-center justify-center text-sky-300">
              <Snowflake className="w-6 h-6" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-lg font-extrabold tracking-tight">Pala Alert</h1>
                <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded bg-sky-500/20 text-sky-300 border border-sky-400/30">
                  AWS Winter Hacks 2026
                </span>
              </div>
              <p className="text-xs text-slate-400">
                A frost warning call that keeps trying until someone hears it · EventBridge · Step Functions · Polly · Twilio
              </p>
            </div>
          </div>

          <nav className="flex flex-wrap items-center gap-1.5">
            {[
              { id: 'dashboard', label: 'Risk Map & Escalations', icon: MapPin },
              {
                id: 'phone',
                label: `Phone Handset${inbox.length ? ` (${inbox.length})` : ''}`,
                icon: Smartphone,
              },
              { id: 'validation', label: 'Jan 2023 Validation', icon: BarChart3 },
              {
                id: 'farmers',
                label: loading ? 'Farmers' : `Farmers (${dashboard.farmers.length})`,
                icon: Users,
              },
            ].map((item) => {
              const Icon = item.icon;
              const active = tab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setTab(item.id)}
                  className={`px-3 py-2 rounded-lg text-xs font-semibold flex items-center gap-1.5 transition cursor-pointer ${
                    active
                      ? 'bg-white text-slate-950 shadow-sm'
                      : 'text-slate-300 hover:bg-slate-800 hover:text-white'
                  }`}
                >
                  <Icon className="w-3.5 h-3.5" />
                  {item.label}
                </button>
              );
            })}
            <button
              type="button"
              onClick={() => (auth.adminRequired && auth.adminAuthenticated ? handleLockAdmin() : setShowAdminPrompt((v) => !v))}
              title={
                auth.adminRequired
                  ? auth.adminAuthenticated
                    ? 'Admin unlocked (click to lock)'
                    : 'Unlock Admin Mode to edit phones and trigger runs'
                  : 'Set optional Admin API Key'
              }
              className={`px-3 py-2 rounded-lg text-xs font-semibold flex items-center gap-1.5 border transition cursor-pointer ${
                auth.adminRequired && !auth.adminAuthenticated
                  ? 'bg-amber-500/20 text-amber-200 border-amber-400/40 hover:bg-amber-500/30'
                  : 'bg-slate-900 text-slate-300 border-slate-700 hover:text-white'
              }`}
            >
              {auth.adminRequired && !auth.adminAuthenticated ? (
                <>
                  <Lock className="w-3.5 h-3.5" />
                  Unlock Admin
                </>
              ) : (
                <>
                  <Unlock className="w-3.5 h-3.5 text-emerald-400" />
                  {auth.adminRequired ? 'Admin Active' : 'Local Mode'}
                </>
              )}
            </button>
          </nav>
        </div>
      </header>

      <main className="max-w-7xl w-full mx-auto px-4 sm:px-6 py-5 space-y-5 flex-1">
        {showAdminPrompt && (
          <form
            onSubmit={handleSaveAdminKey}
            className="bg-slate-900 text-white rounded-xl px-4 py-3 flex flex-wrap items-center justify-between gap-3 shadow-sm"
          >
            <div className="text-xs text-slate-200">
              <strong>Admin Key Required:</strong> Enter your deployed <code>ADMIN_API_KEY</code> to
              unlock farmer editing, unmasked phone numbers, and live alert runs.
            </div>
            <div className="flex items-center gap-2">
              <input
                type="password"
                value={adminInput}
                onChange={(e) => setAdminInput(e.target.value)}
                placeholder="Paste X-Admin-Key"
                className="px-3 py-1.5 rounded-lg bg-slate-800 border border-slate-700 text-xs text-white w-56 focus:outline-none focus:border-sky-400"
              />
              <button
                type="submit"
                className="px-3 py-1.5 rounded-lg bg-sky-500 hover:bg-sky-400 text-xs font-semibold text-white cursor-pointer"
              >
                Unlock
              </button>
              <button
                type="button"
                onClick={() => setShowAdminPrompt(false)}
                className="px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-300 cursor-pointer"
              >
                Cancel
              </button>
            </div>
          </form>
        )}

        {errorMsg && (
          <div className="bg-red-50 border border-red-200 text-red-900 rounded-xl px-4 py-3 text-xs font-medium">
            {errorMsg}
          </div>
        )}

        {statusNote && (
          <div className="bg-sky-50 border border-sky-200 text-sky-900 rounded-xl px-4 py-2.5 text-xs font-medium flex items-center justify-between gap-3">
            <span>{statusNote}</span>
            <button
              type="button"
              onClick={() => setStatusNote('')}
              className="text-sky-700 hover:text-sky-950 font-bold text-xs cursor-pointer"
            >
              ✕
            </button>
          </div>
        )}

        <ControlBar
          mode={mode}
          setMode={setMode}
          waitSeconds={waitSeconds}
          setWaitSeconds={setWaitSeconds}
          runningScore={runningScore}
          runningCheckin={runningCheckin}
          resetting={resetting}
          onRunScoring={handleRunScoring}
          onRunCheckin={handleRunCheckin}
          onResetDemo={handleResetDemo}
          onRefresh={() => loadAll(dashboard.summary.activeDate)}
          activeDate={summary.activeDate}
          availableDates={summary.availableDates || []}
          onSelectDate={(d) => loadAll(d)}
          canManage={canManage}
          onRequestUnlock={() => setShowAdminPrompt(true)}
          loading={loading}
        />

        {/* KPI Cards */}
        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3">
          <div className="bg-white border border-slate-200 rounded-xl p-3.5 shadow-sm">
            <div className="text-[11px] font-semibold uppercase text-slate-500 flex items-center justify-between">
              High Frost Risk <AlertTriangle className="w-3.5 h-3.5 text-red-500" />
            </div>
            <div className="text-2xl font-extrabold text-red-600 mt-1">
              {loading ? '—' : summary.highRisk}
            </div>
            <div className="text-[11px] text-slate-400">
              {loading ? 'Loading fields...' : `of ${summary.totalFarmers} fields`}
            </div>
          </div>

          <div className="bg-white border border-slate-200 rounded-xl p-3.5 shadow-sm">
            <div className="text-[11px] font-semibold uppercase text-slate-500 flex items-center justify-between">
              Confirmed (Press 1) <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500" />
            </div>
            <div className="text-2xl font-extrabold text-emerald-600 mt-1">
              {loading ? '—' : summary.confirmed}
            </div>
            <div className="text-[11px] text-slate-400">Farmer / Family / Relay</div>
          </div>

          <div className="bg-white border border-slate-200 rounded-xl p-3.5 shadow-sm">
            <div className="text-[11px] font-semibold uppercase text-slate-500 flex items-center justify-between">
              Escalating Live <PhoneCall className="w-3.5 h-3.5 text-amber-500" />
            </div>
            <div className="text-2xl font-extrabold text-amber-600 mt-1">
              {loading ? '—' : summary.escalating}
            </div>
            <div className="text-[11px] text-slate-400">Waiting on Step Functions</div>
          </div>

          <div className="bg-white border border-slate-200 rounded-xl p-3.5 shadow-sm">
            <div className="text-[11px] font-semibold uppercase text-slate-500 flex items-center justify-between">
              Unreached <Radio className="w-3.5 h-3.5 text-red-800" />
            </div>
            <div className="text-2xl font-extrabold text-red-900 mt-1">
              {loading ? '—' : summary.unreached}
            </div>
            <div className="text-[11px] text-slate-400">Needs field visit</div>
          </div>

          <div className="bg-white border border-slate-200 rounded-xl p-3.5 shadow-sm col-span-2 sm:col-span-1">
            <div className="text-[11px] font-semibold uppercase text-slate-500 flex items-center justify-between">
              <span>7 AM Frost Reports</span>
              {!loading && summary.morningPending > 0 && (
                <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 animate-pulse">
                  {summary.morningPending} live
                </span>
              )}
            </div>
            <div className="text-2xl font-extrabold text-slate-900 mt-1">
              {loading ? (
                '—'
              ) : (
                <>
                  {summary.morningFrostYes} Yes{' '}
                  <span className="text-sm font-semibold text-slate-400">/ {summary.morningFrostNo} No</span>
                </>
              )}
            </div>
            <div className="text-[11px] text-slate-400">
              {!loading && summary.morningPending > 0
                ? `${summary.morningPending} check-in call(s) ringing live`
                : 'Ground-truth calibration'}
            </div>
          </div>
        </div>

        {tab === 'dashboard' && (
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
            <div className="lg:col-span-6">
              <RiskMap
                farmers={dashboard.farmers}
                alerts={dashboard.alerts}
                reports={dashboard.reports}
                onSelectAlert={(a) => setSelectedCallId(a.alertId)}
              />
            </div>
            <div className="lg:col-span-6">
              <EscalationBoard
                alerts={dashboard.alerts}
                reports={dashboard.reports}
                canManage={canManage}
                onOpenPhone={handleOpenPhone}
                onQuickConfirm={handleQuickConfirm}
                onQuickCheckin={handleQuickCheckin}
              />
            </div>
          </div>
        )}

        {tab === 'phone' && (
          <PhoneSimulator
            calls={inbox}
            selectedAlertId={selectedCallId}
            onSelectCall={setSelectedCallId}
            onPressDigit={handlePressDigit}
          />
        )}

        {tab === 'validation' && <ValidationChart validation={validation} />}

        {tab === 'farmers' && (
          <FarmersManager
            farmers={dashboard.farmers}
            canManage={canManage}
            onRequestUnlock={() => setShowAdminPrompt(true)}
            onUpdateFarmer={handleUpdateFarmer}
            onCreateFarmer={handleCreateFarmer}
          />
        )}
      </main>
    </div>
  );
}

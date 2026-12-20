import React, { useEffect, useRef, useState } from 'react';
import { PhoneIncoming, Volume2, VolumeX, Check, X, Megaphone, Sun } from 'lucide-react';

function playRingTone() {
  try {
    const AudioCtx = window.AudioContext || window.webkitAudioContext;
    if (!AudioCtx) return;
    const ctx = new AudioCtx();
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = 'sine';
    osc.frequency.setValueAtTime(440, ctx.currentTime);
    osc.frequency.setValueAtTime(480, ctx.currentTime + 0.15);
    gain.gain.setValueAtTime(0.08, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.5);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.5);
  } catch {
    // Ignore autoplay errors if browser blocks sound prior to gesture
  }
}

const LANGUAGE_LABELS = { hindi: 'Hindi (hi-IN)', english: 'Indian English (en-IN)' };

// Labels only what actually plays, so the badge never overstates the voice source.
function formatClipSource(clipSource, language) {
  const label = LANGUAGE_LABELS[language] || language;
  if (!clipSource) return 'Audio Preview';
  if (clipSource.startsWith('recorded_human_')) return `Uploaded S3 Recording (${label})`;
  if (clipSource.startsWith('polly_')) return `Amazon Polly Kajal Neural · ${label}`;
  if (clipSource.startsWith('twiml_')) return `Twilio Inline Voice · ${label}`;
  if (clipSource.startsWith('browser_preview_')) return `Browser TTS Preview · ${label} (Polly plays on AWS)`;
  return clipSource;
}

export default function PhoneSimulator({ calls, selectedAlertId, onSelectCall, onPressDigit }) {
  const [speaking, setSpeaking] = useState(false);
  const [pressing, setPressing] = useState(false);
  const [feedback, setFeedback] = useState('');
  const audioRef = useRef(null);

  const activeCall =
    calls.find((c) => c.alertId === selectedAlertId) || (calls.length > 0 ? calls[0] : null);

  useEffect(() => {
    if (activeCall) {
      playRingTone();
    }
    return () => {
      if (window.speechSynthesis) window.speechSynthesis.cancel();
    };
  }, [activeCall?.alertId, activeCall?.stage]);

  const handlePlayVoice = () => {
    if (!activeCall) return;
    if (activeCall.audioUrl && audioRef.current) {
      audioRef.current.currentTime = 0;
      audioRef.current.play().catch(() => {});
      setSpeaking(true);
      return;
    }
    if ('speechSynthesis' in window && activeCall.transcript) {
      window.speechSynthesis.cancel();
      const utter = new SpeechSynthesisUtterance(activeCall.transcript);
      utter.lang = activeCall.language === 'english' ? 'en-IN' : 'hi-IN';
      utter.rate = 0.95;
      utter.onstart = () => setSpeaking(true);
      utter.onend = () => setSpeaking(false);
      utter.onerror = () => setSpeaking(false);
      window.speechSynthesis.speak(utter);
    }
  };

  const handleStopVoice = () => {
    if (audioRef.current) audioRef.current.pause();
    if ('speechSynthesis' in window) window.speechSynthesis.cancel();
    setSpeaking(false);
  };

  const handleKeyPress = async (digit) => {
    if (!activeCall || pressing) return;
    setPressing(true);
    handleStopVoice();
    try {
      await onPressDigit(activeCall, digit);
      setFeedback(
        activeCall.callType === 'checkin'
          ? `Recorded 7 AM check-in: ${digit === '1' ? 'Frost Observed (Yes)' : 'No Frost'}`
          : `Pressed 1 — Step Functions Task Success sent for ${activeCall.farmerName}!`
      );
      setTimeout(() => setFeedback(''), 3500);
    } finally {
      setPressing(false);
    }
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
      {/* Incoming call queue */}
      <div className="lg:col-span-5 bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-200">
          <h2 className="text-sm font-bold text-slate-900">Active Outbound Calls ({calls.length})</h2>
          <p className="text-xs text-slate-500 mt-0.5">
            Real +91 Twilio calls require Admin Mode + an explicit server-side allowlist; all other calls
            play live Amazon Polly MP3 audio safely here.
          </p>
          <p className="text-[11px] text-sky-700 bg-sky-50 border border-sky-200 rounded-lg px-2.5 py-1.5 mt-2">
            <strong>Why Hindi &amp; Indian English?</strong> Amazon Polly natively supports Neural Hindi
            (<code>hi-IN</code>, widely understood across Punjab &amp; Rajasthan) and Indian English
            (<code>en-IN</code>). Our S3 audio resolver also supports pluggable community-recorded MP3 clips
            for regional dialects like Punjabi or Marwari.
          </p>
        </div>
        <div className="divide-y divide-slate-100 max-h-[500px] overflow-y-auto">
          {calls.length === 0 ? (
            <div className="p-8 text-center text-sm text-slate-500">
              No active calls ringing right now. Trigger <strong>Run 6 PM Frost Alert</strong> or{' '}
              <strong>Trigger 7 AM Check-in</strong> from the top bar.
            </div>
          ) : (
            calls.map((call) => {
              const selected = activeCall && activeCall.alertId === call.alertId && activeCall.callType === call.callType;
              return (
                <button
                  key={`${call.callType}-${call.alertId}-${call.stage}`}
                  type="button"
                  onClick={() => onSelectCall(call.alertId)}
                  className={`w-full text-left p-3.5 transition flex items-start justify-between gap-2 cursor-pointer ${
                    selected ? 'bg-amber-50/80 border-l-4 border-l-amber-500' : 'hover:bg-slate-50'
                  }`}
                >
                  <div>
                    <div className="flex items-center gap-2">
                      {call.callType === 'checkin' ? (
                        <Sun className="w-4 h-4 text-amber-500" />
                      ) : call.stage === 'loudspeaker_relay' ? (
                        <Megaphone className="w-4 h-4 text-red-600" />
                      ) : (
                        <PhoneIncoming className="w-4 h-4 text-emerald-600" />
                      )}
                      <span className="font-bold text-sm text-slate-900">{call.targetName}</span>
                    </div>
                    <div className="text-xs text-slate-500 mt-0.5">
                      {call.village} · {call.language.toUpperCase()} · {call.stage.replaceAll('_', ' ')}
                    </div>
                    <div className="text-[11px] font-mono text-slate-400 mt-0.5">{call.targetPhone}</div>
                  </div>
                  <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded bg-amber-100 text-amber-900">
                    Ringing
                  </span>
                </button>
              );
            })
          )}
        </div>
      </div>

      {/* Handset UI */}
      <div className="lg:col-span-7 flex flex-col items-center">
        {feedback && (
          <div className="mb-3 w-full max-w-md px-4 py-2.5 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-900 text-xs font-semibold text-center">
            {feedback}
          </div>
        )}

        <div className="w-full max-w-md bg-slate-950 text-white rounded-[2.2rem] p-6 shadow-2xl border-4 border-slate-800">
          <div className="w-24 h-1.5 bg-slate-800 rounded-full mx-auto mb-5" />

          {!activeCall ? (
            <div className="py-20 text-center text-slate-400">
              <PhoneIncoming className="w-10 h-10 mx-auto mb-3 opacity-40" />
              <p className="text-sm font-semibold text-slate-300">Handset Idle</p>
              <p className="text-xs mt-1">Waiting for a 6 PM frost warning or 7 AM check-in call.</p>
            </div>
          ) : (
            <div>
              <div className="text-center">
                <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-[11px] font-bold uppercase tracking-wider bg-red-500/20 text-red-300 border border-red-500/30">
                  <span className="w-2 h-2 rounded-full bg-red-400 animate-ping" />
                  {activeCall.callType === 'checkin'
                    ? 'Pala Alert · 7 AM Check-in'
                    : `Pala Alert · ${activeCall.stage.replaceAll('_', ' ')}`}
                </span>

                <h3 className="text-xl font-bold mt-3">{activeCall.targetName}</h3>
                <p className="text-xs text-slate-400 font-mono mt-0.5">{activeCall.targetPhone}</p>
                <p className="text-xs text-sky-300 mt-1">
                  {activeCall.village}, {activeCall.district} ·{' '}
                  {activeCall.language.toUpperCase()}
                  {activeCall.callType === 'frost' && ` · Ground Est. ${activeCall.groundMinC}°C`}
                </p>
              </div>

              {/* Voice transcript box */}
              <div className="mt-5 bg-slate-900 border border-slate-800 rounded-2xl p-4">
                <div className="flex items-center justify-between gap-2 mb-2">
                  <span className="text-[11px] font-semibold uppercase tracking-wide text-slate-400">
                    {formatClipSource(activeCall.clipSource, activeCall.language)}
                  </span>
                  <button
                    type="button"
                    onClick={speaking ? handleStopVoice : handlePlayVoice}
                    className="inline-flex items-center gap-1.5 text-xs font-semibold px-2.5 py-1 rounded-lg bg-sky-600 hover:bg-sky-500 text-white shrink-0 cursor-pointer"
                  >
                    {speaking ? <VolumeX className="w-3.5 h-3.5" /> : <Volume2 className="w-3.5 h-3.5" />}
                    {speaking ? 'Stop' : 'Play Voice'}
                  </button>
                </div>
                <p className="text-xs leading-relaxed text-slate-200">{activeCall.transcript}</p>
                {activeCall.audioUrl && (
                  <audio
                    ref={audioRef}
                    src={activeCall.audioUrl}
                    onEnded={() => setSpeaking(false)}
                    className="hidden"
                  />
                )}
              </div>

              {/* DTMF Keypad */}
              <div className="mt-5 grid grid-cols-2 gap-3">
                <button
                  type="button"
                  disabled={pressing}
                  onClick={() => handleKeyPress('1')}
                  className="py-4 px-3 rounded-2xl bg-emerald-600 hover:bg-emerald-500 disabled:opacity-60 text-white font-bold flex flex-col items-center gap-1 shadow-lg transition cursor-pointer"
                >
                  <span className="text-2xl leading-none">1</span>
                  <span className="text-[11px] font-medium flex items-center gap-1">
                    <Check className="w-3.5 h-3.5" />
                    {activeCall.callType === 'checkin' ? 'Yes, Frost Hit' : 'I Heard It'}
                  </span>
                </button>

                <button
                  type="button"
                  disabled={pressing}
                  onClick={() => handleKeyPress('2')}
                  className={`py-4 px-3 rounded-2xl font-bold flex flex-col items-center gap-1 shadow-lg transition cursor-pointer ${
                    activeCall.callType === 'checkin'
                      ? 'bg-sky-600 hover:bg-sky-500 text-white'
                      : 'bg-slate-800 hover:bg-slate-700 text-slate-300'
                  }`}
                >
                  <span className="text-2xl leading-none">2</span>
                  <span className="text-[11px] font-medium flex items-center gap-1">
                    <X className="w-3.5 h-3.5" />
                    {activeCall.callType === 'checkin' ? 'No Frost' : 'Ignore / Let Escalate'}
                  </span>
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

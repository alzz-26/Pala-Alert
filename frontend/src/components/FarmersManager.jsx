import React, { useState } from 'react';
import { Save, UserPlus, Phone, Lock } from 'lucide-react';

export default function FarmersManager({
  farmers,
  canManage = true,
  onRequestUnlock,
  onUpdateFarmer,
  onCreateFarmer,
}) {
  const [editingId, setEditingId] = useState(null);
  const [draft, setDraft] = useState({});
  const [saving, setSaving] = useState(false);
  const [showAdd, setShowAdd] = useState(false);
  const [newFarmer, setNewFarmer] = useState({
    name: '',
    phone: '+91',
    language: 'hindi',
    village: 'Kartarpur',
    district: 'Jalandhar',
    crop: 'potato',
    lat: 31.4414,
    lon: 75.4981,
    familyName: '',
    familyPhone: '+91',
    relayType: 'Gurdwara Granthi',
    relayName: 'Gurdwara Sahib Kartarpur',
    relayPhone: '+91',
  });

  const startEdit = (farmer) => {
    setEditingId(farmer.farmerId);
    setDraft({
      phone: farmer.phone,
      familyPhone: farmer.familyPhone,
      relayPhone: farmer.relayPhone,
      language: farmer.language,
    });
  };

  const handleSave = async (farmerId) => {
    setSaving(true);
    try {
      await onUpdateFarmer(farmerId, draft);
      setEditingId(null);
    } finally {
      setSaving(false);
    }
  };

  const handleAdd = async (e) => {
    e.preventDefault();
    setSaving(true);
    try {
      await onCreateFarmer(newFarmer);
      setShowAdd(false);
      setNewFarmer({ ...newFarmer, name: '', familyName: '' });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="bg-amber-50 border border-amber-200 rounded-xl p-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-start gap-2.5">
          {canManage ? (
            <Phone className="w-4 h-4 text-amber-700 mt-0.5 shrink-0" />
          ) : (
            <Lock className="w-4 h-4 text-amber-700 mt-0.5 shrink-0" />
          )}
          <div className="text-xs text-amber-900">
            {canManage ? (
              <>
                <strong>Live Twilio Demo Tip:</strong> Edit <strong>Gurpreet Singh (F001)</strong> or{' '}
                <strong>Balwinder Singh (F002)</strong> below to use your own allowlisted{' '}
                <code>+91</code> numbers. Placeholder <code>+919800000...</code> numbers stay in the
                simulator so you never burn Twilio credit.
              </>
            ) : (
              <>
                <strong>Public Read-Only View:</strong> Farmer phone numbers are masked publicly to
                protect privacy and prevent unauthorized Twilio calls. Unlock Admin Mode to edit phone
                numbers or add farmers.
              </>
            )}
          </div>
        </div>
        {canManage ? (
          <button
            type="button"
            onClick={() => setShowAdd(!showAdd)}
            className="px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-white text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer"
          >
            <UserPlus className="w-3.5 h-3.5" />
            Add Farmer
          </button>
        ) : (
          <button
            type="button"
            onClick={onRequestUnlock}
            className="px-3 py-1.5 rounded-lg bg-amber-600 hover:bg-amber-700 text-white text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer"
          >
            <Lock className="w-3.5 h-3.5" />
            Unlock Admin
          </button>
        )}
      </div>

      <div className="bg-sky-50 border border-sky-200 rounded-xl px-4 py-2.5 text-xs text-sky-900">
        <strong>Language support:</strong> Voice calls synthesize natively via{' '}
        <strong>Amazon Polly Neural (Kajal)</strong> in <strong>Hindi (hi-IN)</strong>—widely understood
        across Punjab and Rajasthan—and <strong>Indian English (en-IN)</strong>. Polly does not offer a
        Punjabi or Marwari voice yet; the S3 audio layer is built to serve community-recorded MP3 clips at{' '}
        <code>recorded/&lt;lang&gt;/&lt;clip&gt;.mp3</code> whenever added.
      </div>

      {showAdd && (
        <form
          onSubmit={handleAdd}
          className="bg-white border border-slate-200 rounded-xl p-4 grid grid-cols-1 md:grid-cols-4 gap-3"
        >
          <input
            required
            placeholder="Farmer Name"
            value={newFarmer.name}
            onChange={(e) => setNewFarmer({ ...newFarmer, name: e.target.value })}
            className="border border-slate-200 rounded-lg px-3 py-1.5 text-xs"
          />
          <input
            required
            placeholder="Phone (+91...)"
            value={newFarmer.phone}
            onChange={(e) => setNewFarmer({ ...newFarmer, phone: e.target.value })}
            className="border border-slate-200 rounded-lg px-3 py-1.5 text-xs font-mono"
          />
          <input
            required
            placeholder="Village"
            value={newFarmer.village}
            onChange={(e) => setNewFarmer({ ...newFarmer, village: e.target.value })}
            className="border border-slate-200 rounded-lg px-3 py-1.5 text-xs"
          />
          <select
            value={newFarmer.language}
            onChange={(e) => setNewFarmer({ ...newFarmer, language: e.target.value })}
            className="border border-slate-200 rounded-lg px-3 py-1.5 text-xs"
          >
            <option value="hindi">Hindi (Amazon Polly Kajal, hi-IN)</option>
            <option value="english">Indian English (Amazon Polly Kajal, en-IN)</option>
          </select>
          <input
            placeholder="Family Contact Name"
            value={newFarmer.familyName}
            onChange={(e) => setNewFarmer({ ...newFarmer, familyName: e.target.value })}
            className="border border-slate-200 rounded-lg px-3 py-1.5 text-xs"
          />
          <input
            placeholder="Family Phone (+91...)"
            value={newFarmer.familyPhone}
            onChange={(e) => setNewFarmer({ ...newFarmer, familyPhone: e.target.value })}
            className="border border-slate-200 rounded-lg px-3 py-1.5 text-xs font-mono"
          />
          <input
            placeholder="Loudspeaker Relay Phone"
            value={newFarmer.relayPhone}
            onChange={(e) => setNewFarmer({ ...newFarmer, relayPhone: e.target.value })}
            className="border border-slate-200 rounded-lg px-3 py-1.5 text-xs font-mono"
          />
          <button
            type="submit"
            disabled={saving}
            className="bg-emerald-600 hover:bg-emerald-700 text-white rounded-lg px-3 py-1.5 text-xs font-semibold cursor-pointer"
          >
            {saving ? 'Saving...' : 'Save Farmer'}
          </button>
        </form>
      )}

      <div className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-x-auto">
        <table className="w-full text-left text-xs">
          <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 uppercase text-[11px]">
            <tr>
              <th className="px-4 py-3">Farmer</th>
              <th className="px-4 py-3">Village / Crop</th>
              <th className="px-4 py-3">Language</th>
              <th className="px-4 py-3">Farmer Phone</th>
              <th className="px-4 py-3">Family Phone</th>
              <th className="px-4 py-3">Loudspeaker Relay</th>
              <th className="px-4 py-3 text-right">Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {farmers.map((f) => {
              const isEditing = editingId === f.farmerId;
              return (
                <tr key={f.farmerId} className="hover:bg-slate-50/70">
                  <td className="px-4 py-3">
                    <div className="font-bold text-slate-900">{f.name}</div>
                    <div className="text-[11px] text-slate-400 font-mono">{f.farmerId}</div>
                  </td>
                  <td className="px-4 py-3">
                    <div className="font-medium text-slate-800">
                      {f.village}, {f.district}
                    </div>
                    <div className="text-[11px] text-slate-500 capitalize">{f.crop}</div>
                  </td>
                  <td className="px-4 py-3">
                    {isEditing ? (
                      <select
                        value={draft.language}
                        onChange={(e) => setDraft({ ...draft, language: e.target.value })}
                        className="border border-slate-300 rounded px-2 py-1 text-xs"
                      >
                        <option value="hindi">hindi</option>
                        <option value="english">english</option>
                      </select>
                    ) : (
                      <span className="capitalize font-medium px-2 py-0.5 rounded bg-slate-100 text-slate-700">
                        {f.language}
                      </span>
                    )}
                  </td>
                  <td className="px-4 py-3 font-mono">
                    {isEditing ? (
                      <input
                        value={draft.phone}
                        onChange={(e) => setDraft({ ...draft, phone: e.target.value })}
                        className="border border-slate-300 rounded px-2 py-1 w-36 text-xs"
                      />
                    ) : (
                      f.phone
                    )}
                  </td>
                  <td className="px-4 py-3 font-mono">
                    {isEditing ? (
                      <input
                        value={draft.familyPhone}
                        onChange={(e) => setDraft({ ...draft, familyPhone: e.target.value })}
                        className="border border-slate-300 rounded px-2 py-1 w-36 text-xs"
                      />
                    ) : (
                      <div>
                        <div>{f.familyPhone}</div>
                        <div className="font-sans text-[10px] text-slate-400">{f.familyName}</div>
                      </div>
                    )}
                  </td>
                  <td className="px-4 py-3 font-mono">
                    {isEditing ? (
                      <input
                        value={draft.relayPhone}
                        onChange={(e) => setDraft({ ...draft, relayPhone: e.target.value })}
                        className="border border-slate-300 rounded px-2 py-1 w-36 text-xs"
                      />
                    ) : (
                      <div>
                        <div>{f.relayPhone}</div>
                        <div className="font-sans text-[10px] text-slate-400">{f.relayType}</div>
                      </div>
                    )}
                  </td>
                  <td className="px-4 py-3 text-right">
                    {!canManage ? (
                      <span className="text-[11px] text-slate-400">Locked</span>
                    ) : isEditing ? (
                      <button
                        type="button"
                        disabled={saving}
                        onClick={() => handleSave(f.farmerId)}
                        className="px-2.5 py-1 rounded bg-emerald-600 hover:bg-emerald-700 text-white font-semibold inline-flex items-center gap-1 cursor-pointer"
                      >
                        <Save className="w-3 h-3" /> Save
                      </button>
                    ) : (
                      <button
                        type="button"
                        onClick={() => startEdit(f)}
                        className="px-2.5 py-1 rounded border border-slate-200 hover:bg-slate-100 text-slate-700 font-semibold cursor-pointer"
                      >
                        Edit Phones
                      </button>
                    )}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

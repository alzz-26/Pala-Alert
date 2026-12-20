import React, { useEffect, useRef } from 'react';
import L from 'leaflet';

function markerStyle(alert) {
  if (!alert) {
    return { fill: '#94a3b8', stroke: '#475569', radius: 8 };
  }
  if (alert.status === 'CONFIRMED') {
    return { fill: '#10b981', stroke: '#065f46', radius: 10 };
  }
  if (alert.status === 'UNREACHED') {
    return { fill: '#991b1b', stroke: '#450a0a', radius: 11 };
  }
  if (alert.status === 'CALLING' || alert.status === 'ESCALATING') {
    return { fill: '#f59e0b', stroke: '#b45309', radius: 11 };
  }
  if (alert.riskLevel === 'HIGH') {
    return { fill: '#dc2626', stroke: '#7f1d1d', radius: 10 };
  }
  if (alert.riskLevel === 'MEDIUM') {
    return { fill: '#fde047', stroke: '#a16207', radius: 9 };
  }
  return { fill: '#0284c7', stroke: '#075985', radius: 8 };
}

export default function RiskMap({ farmers, alerts, reports, onSelectAlert }) {
  const containerRef = useRef(null);
  const mapRef = useRef(null);
  const layerRef = useRef(null);
  const hasFittedRef = useRef(false);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    const map = L.map(containerRef.current, {
      center: [29.2, 75.8],
      zoom: 6,
      scrollWheelZoom: true,
    });
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap contributors',
      maxZoom: 18,
    }).addTo(map);
    layerRef.current = L.layerGroup().addTo(map);
    mapRef.current = map;

    const handleResize = () => {
      map.invalidateSize();
    };
    window.addEventListener('resize', handleResize);
    setTimeout(() => map.invalidateSize(), 150);

    return () => {
      window.removeEventListener('resize', handleResize);
      map.remove();
      mapRef.current = null;
      layerRef.current = null;
      hasFittedRef.current = false;
    };
  }, []);

  useEffect(() => {
    const layer = layerRef.current;
    if (!layer) return;
    layer.clearLayers();

    const alertByFarmer = new Map(alerts.map((a) => [a.farmerId, a]));
    const reportByFarmer = new Map(reports.map((r) => [r.farmerId, r]));

    farmers.forEach((farmer) => {
      const alert = alertByFarmer.get(farmer.farmerId);
      const report = reportByFarmer.get(farmer.farmerId);
      const style = markerStyle(alert);

      const hasGroundReport = report && typeof report.frostObserved === 'boolean';
      const isCallingCheckin = report && !hasGroundReport && report.status === 'CALLING_CHECKIN';

      if (hasGroundReport) {
        L.circleMarker([farmer.lat, farmer.lon], {
          radius: style.radius + 5,
          fill: false,
          color: report.frostObserved ? '#dc2626' : '#059669',
          weight: 2.5,
          opacity: 0.95,
          dashArray: '4 3',
          interactive: false,
        }).addTo(layer);
      } else if (isCallingCheckin) {
        L.circleMarker([farmer.lat, farmer.lon], {
          radius: style.radius + 5,
          fill: false,
          color: '#f59e0b',
          weight: 2,
          opacity: 0.85,
          dashArray: '3 3',
          interactive: false,
        }).addTo(layer);
      }

      const circle = L.circleMarker([farmer.lat, farmer.lon], {
        radius: style.radius,
        fillColor: style.fill,
        color: style.stroke,
        weight: 2.5,
        opacity: 1,
        fillOpacity: 0.85,
      });

      const reportBadge = hasGroundReport
        ? `<div style="margin-top:6px;padding:3px 6px;border-radius:4px;font-size:11px;font-weight:600;background:${
            report.frostObserved ? '#fee2e2;color:#991b1b' : '#dcfce7;color:#166534'
          }">7 AM Ground Report: ${report.frostObserved ? 'Frost Observed (Yes)' : 'No Frost'}</div>`
        : isCallingCheckin
          ? `<div style="margin-top:6px;padding:3px 6px;border-radius:4px;font-size:11px;font-weight:600;background:#fef3c7;color:#92400e">7 AM Check-in: Calling farmer...</div>`
          : '';

      const html = `
        <div style="min-width:190px;font-family:system-ui,sans-serif">
          <div style="font-weight:700;font-size:13px;color:#0f172a">${farmer.village}, ${farmer.district}</div>
          <div style="font-size:12px;color:#475569;margin-bottom:6px">${farmer.name} · ${farmer.crop} (${farmer.language})</div>
          ${
            alert
              ? `<div style="font-size:12px;line-height:1.5">
                  <div><strong>Risk:</strong> ${alert.riskLevel} · <strong>Status:</strong> ${alert.status}</div>
                  <div><strong>2m Air:</strong> ${alert.tminAirC}°C → <strong>Ground:</strong> ${alert.groundMinC}°C</div>
                  <div><strong>Stage:</strong> ${alert.currentStage} (Attempts: ${alert.attempts || 0})</div>
                 </div>`
              : `<div style="font-size:12px;color:#64748b">Run 6 PM scoring to compute tonight's frost risk.</div>`
          }
          ${reportBadge}
        </div>
      `;

      circle.bindPopup(html);
      if (hasGroundReport) {
        circle.bindTooltip(
          report.frostObserved ? '❄ Frost: Yes' : '✓ No Frost',
          {
            permanent: true,
            direction: 'top',
            offset: [0, -10],
            className: report.frostObserved
              ? 'frost-report-tooltip frost-report-tooltip-yes'
              : 'frost-report-tooltip frost-report-tooltip-no',
          }
        );
      }
      circle.on('click', () => {
        if (alert && onSelectAlert) onSelectAlert(alert);
      });
      circle.addTo(layer);
    });

    const map = mapRef.current;
    if (map && farmers.length > 0 && !hasFittedRef.current) {
      const bounds = L.latLngBounds(farmers.map((f) => [f.lat, f.lon]));
      map.invalidateSize();
      map.fitBounds(bounds, { padding: [28, 28], maxZoom: 7 });
      hasFittedRef.current = true;
    }
  }, [farmers, alerts, reports, onSelectAlert]);

  return (
    <div className="bg-white border border-slate-200 rounded-xl overflow-hidden shadow-sm flex flex-col">
      <div className="px-4 py-3 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-bold text-slate-900">Village Ground-Frost & Confirmation Map</h2>
          <p className="text-xs text-slate-500">
            Punjab (Jalandhar potato belt) &amp; Rajasthan (Bharatpur, Hanumangarh mustard belts)
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3 text-[11px] font-medium text-slate-600">
          <span className="flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-full bg-emerald-500 inline-block" /> Confirmed
          </span>
          <span className="flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-full bg-amber-500 inline-block" /> Calling / Escalating
          </span>
          <span className="flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-full bg-red-600 inline-block" /> High Risk
          </span>
          <span className="flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-full bg-yellow-300 border border-yellow-700 inline-block" /> Medium Risk
          </span>
          <span className="flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-full bg-red-900 inline-block" /> Unreached
          </span>
          <span className="flex items-center gap-1">
            <span className="w-2.5 h-2.5 rounded-full bg-sky-600 inline-block" /> Safe
          </span>
          <span className="flex items-center gap-1">
            <span className="px-1.5 py-0.5 rounded bg-red-100 text-red-800 border border-red-300 text-[10px] font-bold">❄ Frost</span> 7 AM Report
          </span>
        </div>
      </div>
      <div ref={containerRef} className="w-full h-[360px] sm:h-[460px]" />
    </div>
  );
}

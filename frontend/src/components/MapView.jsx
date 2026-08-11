import { useEffect } from 'react'
import {
  Circle,
  MapContainer,
  Marker,
  Polygon,
  Polyline,
  Popup,
  TileLayer,
  useMap,
  useMapEvents,
} from 'react-leaflet'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import { RISK_COLORS, SERVICE_ICONS, ZONE_COLORS, titleize, timeAgo } from './common'

export const CHENNAI = [13.0827, 80.2707]

function touristIcon(riskLevel, initials, hasSOS) {
  return L.divIcon({
    className: '',
    html: `<div class="tourist-pin ${hasSOS ? 'sos' : ''}" style="background:${
      RISK_COLORS[riskLevel] || RISK_COLORS.safe
    }">${hasSOS ? '!' : initials}</div>`,
    iconSize: [26, 26],
    iconAnchor: [13, 13],
    popupAnchor: [0, -14],
  })
}

function serviceIcon(type) {
  return L.divIcon({
    className: '',
    html: `<div class="service-pin">${SERVICE_ICONS[type] || '📍'}</div>`,
    iconSize: [22, 22],
    iconAnchor: [11, 11],
    popupAnchor: [0, -12],
  })
}

const initialsOf = (name = '?') =>
  name
    .split(' ')
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0])
    .join('')
    .toUpperCase()

/** Keeps the viewport on a moving target without fighting manual panning. */
function Recenter({ center, zoom }) {
  const map = useMap()
  useEffect(() => {
    if (center && Number.isFinite(center[0]) && Number.isFinite(center[1])) {
      map.setView(center, zoom ?? map.getZoom(), { animate: true })
    }
  }, [center?.[0], center?.[1], zoom]) // eslint-disable-line react-hooks/exhaustive-deps
  return null
}

function ClickCapture({ onMapClick }) {
  useMapEvents({
    click(event) {
      onMapClick?.([event.latlng.lat, event.latlng.lng])
    },
  })
  return null
}

export default function MapView({
  center = CHENNAI,
  zoom = 12,
  height = 520,
  zones = [],
  tourists = [],
  services = [],
  track = [],
  markers = [],
  recenterTo = null,
  onMapClick = null,
  onTouristClick = null,
  showLegend = true,
  children,
}) {
  return (
    <div className="map-shell">
      <MapContainer
        center={center}
        zoom={zoom}
        style={{ height, width: '100%' }}
        scrollWheelZoom
      >
        <TileLayer
          url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
          maxZoom={19}
        />

        {recenterTo && <Recenter center={recenterTo} zoom={zoom} />}
        {onMapClick && <ClickCapture onMapClick={onMapClick} />}

        {/* Geo-fences */}
        {zones.map((zone) => {
          const color = ZONE_COLORS[zone.category] || '#94a3b8'
          const style = {
            color,
            weight: 2,
            fillColor: color,
            fillOpacity: zone.category === 'restricted' ? 0.28 : 0.16,
            dashArray: zone.category === 'restricted' ? '6 4' : undefined,
          }
          const popup = (
            <Popup>
              <b>{zone.name}</b>
              <br />
              <span style={{ color }}>{titleize(zone.category)}</span> · risk{' '}
              {(zone.risk_weight * 100).toFixed(0)}%
              {zone.description && (
                <>
                  <br />
                  <span style={{ opacity: 0.8 }}>{zone.description}</span>
                </>
              )}
            </Popup>
          )

          return zone.shape === 'polygon' && zone.polygon?.length ? (
            <Polygon key={`z${zone.id}`} positions={zone.polygon} pathOptions={style}>
              {popup}
            </Polygon>
          ) : zone.center_lat != null ? (
            <Circle
              key={`z${zone.id}`}
              center={[zone.center_lat, zone.center_lng]}
              radius={zone.radius_m}
              pathOptions={style}
            >
              {popup}
            </Circle>
          ) : null
        })}

        {/* Movement history */}
        {track.length > 1 && (
          <Polyline
            positions={track.map((p) => [p.lat, p.lng])}
            pathOptions={{ color: '#22d3ee', weight: 3, opacity: 0.75, dashArray: '5 6' }}
          />
        )}

        {/* Emergency services */}
        {services.map((svc) => (
          <Marker
            key={`s${svc.id}`}
            position={[svc.lat, svc.lng]}
            icon={serviceIcon(svc.service_type)}
          >
            <Popup>
              <b>{svc.name}</b>
              <br />
              {titleize(svc.service_type)}
              {svc.distance_m != null && ` · ${(svc.distance_m / 1000).toFixed(2)} km away`}
              {svc.phone && (
                <>
                  <br />
                  ☎ {svc.phone}
                </>
              )}
              {svc.address && (
                <>
                  <br />
                  <span style={{ opacity: 0.8 }}>{svc.address}</span>
                </>
              )}
            </Popup>
          </Marker>
        ))}

        {/* Tourists */}
        {tourists
          .filter((t) => t.lat != null && t.lng != null)
          .map((t) => (
            <Marker
              key={`t${t.id}`}
              position={[t.lat, t.lng]}
              icon={touristIcon(t.risk_level, initialsOf(t.full_name), t.open_sos)}
              eventHandlers={
                onTouristClick ? { click: () => onTouristClick(t) } : undefined
              }
            >
              <Popup>
                <b>{t.full_name}</b>
                <br />
                Risk: <span style={{ color: RISK_COLORS[t.risk_level] }}>
                  {titleize(t.risk_level)}
                </span>{' '}
                · Safety {t.safety_score}/100
                <br />
                Last seen {timeAgo(t.last_seen)}
                {t.active_zones?.length > 0 && (
                  <>
                    <br />
                    In: {t.active_zones.join(', ')}
                  </>
                )}
                {t.open_sos && (
                  <>
                    <br />
                    <b style={{ color: '#f43f5e' }}>⚠ ACTIVE SOS</b>
                  </>
                )}
              </Popup>
            </Marker>
          ))}

        {/* Ad-hoc pins (draft zones, SOS locations, itinerary stops) */}
        {markers.map((m, index) => (
          <Circle
            key={`m${index}`}
            center={[m.lat, m.lng]}
            radius={m.radius ?? 60}
            pathOptions={{
              color: m.color || '#22d3ee',
              fillColor: m.color || '#22d3ee',
              fillOpacity: 0.35,
              weight: 2,
            }}
          >
            {m.label && <Popup>{m.label}</Popup>}
          </Circle>
        ))}

        {children}
      </MapContainer>

      {showLegend && (
        <div className="map-legend">
          {Object.entries(ZONE_COLORS).map(([key, color]) => (
            <span className="legend-item" key={key}>
              <i className="legend-swatch" style={{ background: color }} />
              {titleize(key)}
            </span>
          ))}
          <span className="legend-item">
            <i className="legend-swatch" style={{ background: '#22d3ee', borderRadius: '50%' }} />
            Emergency service
          </span>
        </div>
      )}
    </div>
  )
}

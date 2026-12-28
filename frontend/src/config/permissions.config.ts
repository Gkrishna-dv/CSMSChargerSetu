export const permissionKeys = {
  analyticsRead: 'analytics.read', partnersManage: 'partners.manage', stationsManage: 'stations.manage',
  chargersManage: 'chargers.manage', ocppOperate: 'ocpp.operate', sessionsRead: 'sessions.read',
  tariffsManage: 'tariffs.manage', ticketsManage: 'tickets.manage', whatsappSend: 'whatsapp.send',
  walletsRead: 'wallets.read', teamManage: 'team.manage', settingsManage: 'settings.manage',
} as const;
export type PermissionKey = typeof permissionKeys[keyof typeof permissionKeys];
export const defaultRolePermissions: Record<string, PermissionKey[]> = {
  Admin: Object.values(permissionKeys),
  'Service Engg': ['chargers.manage', 'ocpp.operate', 'tickets.manage'],
};

export const accessOptions: { key: PermissionKey; label: string; description: string }[] = [
  { key: 'analytics.read', label: 'Analytics', description: 'View network performance and revenue insights.' },
  { key: 'partners.manage', label: 'Partners', description: 'Manage roaming and revenue-sharing partners.' },
  { key: 'stations.manage', label: 'Stations', description: 'Create and manage charging locations.' },
  { key: 'chargers.manage', label: 'Chargers', description: 'Manage charger hardware and configuration.' },
  { key: 'ocpp.operate', label: 'OCPP operations', description: 'Send operational commands to connected chargers.' },
  { key: 'sessions.read', label: 'Charging sessions', description: 'View charging and payment session records.' },
  { key: 'tariffs.manage', label: 'Tariffs', description: 'Manage charging rates and schedules.' },
  { key: 'tickets.manage', label: 'Tickets', description: 'Manage complaints and maintenance tickets.' },
  { key: 'whatsapp.send', label: 'WhatsApp', description: 'Manage templates and send messages.' },
  { key: 'wallets.read', label: 'Wallets', description: 'View driver wallet records.' },
  { key: 'team.manage', label: 'Team & roles', description: 'Manage workspace members and permissions.' },
  { key: 'settings.manage', label: 'Settings', description: 'Manage workspace configuration.' },
];

export const routePermissions: Record<string, PermissionKey> = {
  '/overview': 'analytics.read',
  '/analytics': 'analytics.read',
  '/partners': 'partners.manage',
  '/stations': 'stations.manage',
  '/chargers': 'chargers.manage',
  '/upi/sessions': 'sessions.read',
  '/upi/tariffs': 'tariffs.manage',
  '/upi/schedules': 'tariffs.manage',
  '/business/payments': 'sessions.read',
  '/business/settlements': 'partners.manage',
  '/business/ocpi': 'partners.manage',
  '/customers': 'sessions.read',
  '/rfid': 'sessions.read',
  '/ocpp': 'ocpp.operate',
  '/upgrade/power-allocation': 'chargers.manage',
  '/upgrade/ev-database': 'chargers.manage',
  '/upgrade/compatibility': 'chargers.manage',
  '/upgrade/firmware': 'chargers.manage',
  '/upgrade/capabilities': 'chargers.manage',
  '/upgrade/hardware-history': 'chargers.manage',
  '/tickets': 'tickets.manage',
  '/whatsapp/templates': 'whatsapp.send',
  '/whatsapp/send': 'whatsapp.send',
  '/wallets': 'wallets.read',
  '/team': 'team.manage',
  '/settings': 'settings.manage',
};

export function hasPermission(role: string, permissions: unknown, permission: PermissionKey): boolean {
  if (role === 'admin') return true;
  return Array.isArray(permissions) && permissions.includes(permission);
}

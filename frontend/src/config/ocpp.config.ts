export type OcppCategory =
  | 'CORE'
  | 'SMART CHARGING'
  | 'RESERVATIONS'
  | 'MAINTENANCE'
  | 'VENDOR EXTENSIONS';

export type OcppFieldSpec = {
  name: string;
  label: string;
  type?: 'text' | 'number' | 'select' | 'json';
  required?: boolean;
  defaultValue?: string;
  placeholder?: string;
  options?: string[];
  hint?: string;
};

export type OcppCommandSpec = {
  id: string;
  category: OcppCategory;
  action: string;
  label: string;
  presetPayload?: Record<string, unknown>;
  fields: OcppFieldSpec[];
};

export const OCPP_CATEGORIES: OcppCategory[] = [
  'CORE',
  'SMART CHARGING',
  'RESERVATIONS',
  'MAINTENANCE',
  'VENDOR EXTENSIONS',
];

export const ocppCommands: OcppCommandSpec[] = [
  // CORE
  {
    id: 'remote-start',
    category: 'CORE',
    action: 'RemoteStartTransaction',
    label: 'Remote Start',
    fields: [
      { name: 'idTag', label: 'ID Tag / RFID', required: true, placeholder: 'e.g. RFID-1001' },
      { name: 'connectorId', label: 'Connector ID', type: 'number', defaultValue: '1', placeholder: '1' },
    ],
  },
  {
    id: 'remote-stop',
    category: 'CORE',
    action: 'RemoteStopTransaction',
    label: 'Remote Stop',
    fields: [
      { name: 'transactionId', label: 'OCPP Transaction ID', type: 'number', required: true, placeholder: 'e.g. 1' },
    ],
  },
  {
    id: 'reset',
    category: 'CORE',
    action: 'Reset',
    label: 'Reset',
    fields: [
      { name: 'type', label: 'Reset Type', type: 'select', defaultValue: 'Soft', options: ['Soft', 'Hard'] },
    ],
  },
  {
    id: 'unlock-connector',
    category: 'CORE',
    action: 'UnlockConnector',
    label: 'Unlock Connector',
    fields: [
      { name: 'connectorId', label: 'Connector ID', type: 'number', required: true, defaultValue: '1', placeholder: '1' },
    ],
  },
  {
    id: 'clear-cache',
    category: 'CORE',
    action: 'ClearCache',
    label: 'Clear Cache',
    fields: [],
  },
  {
    id: 'change-availability',
    category: 'CORE',
    action: 'ChangeAvailability',
    label: 'Change Availability',
    fields: [
      { name: 'connectorId', label: 'Connector ID (0 = All)', type: 'number', required: true, defaultValue: '0', placeholder: '0' },
      { name: 'type', label: 'Availability', type: 'select', defaultValue: 'Operative', options: ['Operative', 'Inoperative'] },
    ],
  },
  {
    id: 'get-configuration',
    category: 'CORE',
    action: 'GetConfiguration',
    label: 'Get Configuration',
    fields: [
      { name: 'key', label: 'Keys (comma-separated, optional)', placeholder: 'HeartbeatInterval,MeterValueSampleInterval', hint: 'Leave empty to request all supported keys.' },
    ],
  },
  {
    id: 'set-configuration',
    category: 'CORE',
    action: 'ChangeConfiguration',
    label: 'Set Configuration',
    fields: [
      { name: 'key', label: 'Configuration Key', required: true, placeholder: 'HeartbeatInterval' },
      { name: 'value', label: 'Value', required: true, placeholder: '60' },
    ],
  },
  {
    id: 'trigger-status',
    category: 'CORE',
    action: 'TriggerMessage',
    label: 'Trigger Status',
    presetPayload: { requestedMessage: 'StatusNotification' },
    fields: [
      { name: 'connectorId', label: 'Connector ID (optional)', type: 'number', placeholder: '1' },
    ],
  },
  {
    id: 'trigger-message',
    category: 'CORE',
    action: 'TriggerMessage',
    label: 'Trigger Message',
    fields: [
      {
        name: 'requestedMessage',
        label: 'Requested Message',
        type: 'select',
        defaultValue: 'StatusNotification',
        options: ['StatusNotification', 'Heartbeat', 'MeterValues', 'BootNotification', 'FirmwareStatusNotification', 'DiagnosticsStatusNotification'],
      },
      { name: 'connectorId', label: 'Connector ID (optional)', type: 'number', placeholder: '1' },
    ],
  },
  {
    id: 'meter-values',
    category: 'CORE',
    action: 'TriggerMessage',
    label: 'Meter Values',
    presetPayload: { requestedMessage: 'MeterValues' },
    fields: [
      { name: 'connectorId', label: 'Connector ID (optional)', type: 'number', defaultValue: '1', placeholder: '1' },
    ],
  },
  {
    id: 'get-local-list',
    category: 'CORE',
    action: 'GetLocalListVersion',
    label: 'Get Local List',
    fields: [],
  },
  {
    id: 'set-local-list',
    category: 'CORE',
    action: 'SendLocalList',
    label: 'Set Local List',
    fields: [
      { name: 'listVersion', label: 'List Version', type: 'number', required: true, defaultValue: '1' },
      { name: 'updateType', label: 'Update Type', type: 'select', defaultValue: 'Full', options: ['Full', 'Differential'] },
      { name: 'localAuthorizationList', label: 'Authorization List JSON (optional)', type: 'json', placeholder: '[{"idTag":"RFID-1001","idTagInfo":{"status":"Accepted"}}]' },
    ],
  },

  // SMART CHARGING
  {
    id: 'set-profile',
    category: 'SMART CHARGING',
    action: 'SetChargingProfile',
    label: 'Set Profile',
    fields: [
      { name: 'connectorId', label: 'Connector ID', type: 'number', required: true, defaultValue: '1' },
      {
        name: 'csChargingProfiles',
        label: 'Charging Profile JSON',
        type: 'json',
        required: true,
        defaultValue: '{"chargingProfileId":1,"stackLevel":0,"chargingProfilePurpose":"TxDefaultProfile","chargingProfileKind":"Absolute","chargingSchedule":{"chargingRateUnit":"W","chargingSchedulePeriod":[{"startPeriod":0,"limit":60000}]}}',
      },
    ],
  },
  {
    id: 'clear-profile',
    category: 'SMART CHARGING',
    action: 'ClearChargingProfile',
    label: 'Clear Profile',
    fields: [
      { name: 'id', label: 'Profile ID (optional)', type: 'number' },
      { name: 'connectorId', label: 'Connector ID (optional)', type: 'number' },
      { name: 'chargingProfilePurpose', label: 'Purpose (optional)', type: 'select', options: ['', 'ChargePointMaxProfile', 'TxDefaultProfile', 'TxProfile'] },
    ],
  },
  {
    id: 'get-schedule',
    category: 'SMART CHARGING',
    action: 'GetCompositeSchedule',
    label: 'Get Schedule',
    fields: [
      { name: 'connectorId', label: 'Connector ID', type: 'number', required: true, defaultValue: '1' },
      { name: 'duration', label: 'Duration (s)', type: 'number', required: true, defaultValue: '3600' },
      { name: 'chargingRateUnit', label: 'Rate Unit', type: 'select', defaultValue: 'W', options: ['W', 'A'] },
    ],
  },

  // RESERVATIONS
  {
    id: 'reserve-now',
    category: 'RESERVATIONS',
    action: 'ReserveNow',
    label: 'Reserve Now',
    fields: [
      { name: 'connectorId', label: 'Connector ID', type: 'number', required: true, defaultValue: '1' },
      { name: 'reservationId', label: 'Reservation ID', type: 'number', required: true, defaultValue: '101' },
      { name: 'idTag', label: 'ID Tag', required: true, placeholder: 'e.g. RFID-1001' },
      { name: 'expiryDate', label: 'Expiry Date (ISO 8601)', required: true, defaultValue: new Date(Date.now() + 1800_000).toISOString() },
    ],
  },
  {
    id: 'cancel-reservation',
    category: 'RESERVATIONS',
    action: 'CancelReservation',
    label: 'Cancel Reservation',
    fields: [
      { name: 'reservationId', label: 'Reservation ID', type: 'number', required: true, placeholder: 'e.g. 101' },
    ],
  },

  // MAINTENANCE
  {
    id: 'get-diagnostics',
    category: 'MAINTENANCE',
    action: 'GetDiagnostics',
    label: 'Get Diagnostics',
    fields: [
      { name: 'location', label: 'Upload URL (FTP/HTTPS)', required: true, placeholder: 'https://your-server/diagnostics' },
      { name: 'retries', label: 'Retries (optional)', type: 'number', placeholder: '2' },
    ],
  },
  {
    id: 'update-firmware',
    category: 'MAINTENANCE',
    action: 'UpdateFirmware',
    label: 'Update Firmware',
    fields: [
      { name: 'location', label: 'Authorized Firmware URL', required: true, placeholder: 'https://...' },
      { name: 'retrieveDate', label: 'Retrieve Date (ISO 8601)', required: true, defaultValue: new Date().toISOString() },
    ],
  },

  // VENDOR EXTENSIONS
  {
    id: 'data-transfer',
    category: 'VENDOR EXTENSIONS',
    action: 'DataTransfer',
    label: 'Data Transfer',
    fields: [
      { name: 'vendorId', label: 'Vendor ID', required: true, defaultValue: 'ChargerSetu', placeholder: 'Vendor identifier' },
      { name: 'messageId', label: 'Message ID (optional)', placeholder: 'CustomAction' },
      { name: 'data', label: 'Data Payload (string/JSON)', placeholder: '{"key":"value"}' },
    ],
  },
  {
    id: 'display-message',
    category: 'VENDOR EXTENSIONS',
    action: 'DataTransfer',
    label: 'Display Message',
    presetPayload: { vendorId: 'ChargerSetu', messageId: 'DisplayMessage' },
    fields: [
      { name: 'data', label: 'Screen Message Text', required: true, placeholder: 'Welcome to ChargerSetu Fast Charging' },
    ],
  },
  {
    id: 'display-qr-code',
    category: 'VENDOR EXTENSIONS',
    action: 'DataTransfer',
    label: 'Display QR Code',
    presetPayload: { vendorId: 'ChargerSetu', messageId: 'DisplayQRCode' },
    fields: [
      { name: 'data', label: 'QR URL / Payload', required: true, placeholder: 'https://app.chargersetu.in/qr/CS-01' },
    ],
  },
];

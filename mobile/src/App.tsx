import React, { useEffect, useState } from 'react';
import { SafeAreaView, ScrollView, StyleSheet, Text, TextInput, TouchableOpacity, View } from 'react-native';
import { mobileApi, setMobileToken } from './api/client';
import { theme } from './theme';

type Tab = 'Stations' | 'Scan QR' | 'Sessions' | 'Wallet' | 'Profile';

export default function App() {
  const [token, setToken] = useState('');
  const [registerMode, setRegisterMode] = useState(false);
  const [mobile, setMobile] = useState('');
  const [password, setPassword] = useState('');
  const [fullName, setFullName] = useState('');
  const [vehicleModel, setVehicleModel] = useState('');
  const [tab, setTab] = useState<Tab>('Stations');
  const [stations, setStations] = useState<Array<Record<string, unknown>>>([]);
  const [qrInput, setQrInput] = useState('');
  const [scanned, setScanned] = useState<Record<string, unknown> | null>(null);
  const [amount, setAmount] = useState('100');
  const [payMethod, setPayMethod] = useState('Wallet');
  const [wallet, setWallet] = useState<Record<string, unknown> | null>(null);
  const [history, setHistory] = useState<Array<Record<string, unknown>>>([]);
  const [profile, setProfile] = useState<Record<string, unknown> | null>(null);
  const [message, setMessage] = useState('');

  const handleAuth = async () => {
    setMessage('');
    try {
      const res = registerMode
        ? await mobileApi.register({ full_name: fullName, mobile, password, vehicle_model: vehicleModel })
        : await mobileApi.login({ mobile, password });
      setMobileToken(res.access_token);
      setToken(res.access_token);
    } catch (err) {
      setMessage(err instanceof Error ? err.message : 'Authentication failed');
    }
  };

  useEffect(() => {
    if (!token) return;
    void mobileApi.nearbyStations().then(setStations).catch(() => undefined);
    void mobileApi.wallet().then(setWallet).catch(() => undefined);
    void mobileApi.sessions().then((d) => setHistory(d.sessions || [])).catch(() => undefined);
    void mobileApi.profile().then(setProfile).catch(() => undefined);
  }, [token, tab]);

  if (!token) {
    return (
      <SafeAreaView style={styles.container}>
        <View style={styles.card}>
          <Text style={styles.brand}>CHARGERSETU</Text>
          <Text style={styles.sub}>{registerMode ? 'Create EV Driver Account' : 'Driver Sign In'}</Text>
          {registerMode && (
            <>
              <TextInput style={styles.input} placeholder="Full name" placeholderTextColor={theme.muted} value={fullName} onChangeText={setFullName} />
              <TextInput style={styles.input} placeholder="EV Model (optional)" placeholderTextColor={theme.muted} value={vehicleModel} onChangeText={setVehicleModel} />
            </>
          )}
          <TextInput style={styles.input} placeholder="Mobile (+91...)" placeholderTextColor={theme.muted} value={mobile} onChangeText={setMobile} keyboardType="phone-pad" />
          <TextInput style={styles.input} placeholder="Password (min 8 chars)" placeholderTextColor={theme.muted} value={password} onChangeText={setPassword} secureTextEntry />
          {!!message && <Text style={styles.error}>{message}</Text>}
          <TouchableOpacity style={styles.primaryBtn} onPress={() => void handleAuth()}>
            <Text style={styles.primaryText}>{registerMode ? 'Register' : 'Sign In'}</Text>
          </TouchableOpacity>
          <TouchableOpacity onPress={() => setRegisterMode((v) => !v)}>
            <Text style={styles.link}>{registerMode ? 'Already registered? Sign in' : 'New driver? Create account'}</Text>
          </TouchableOpacity>
        </View>
      </SafeAreaView>
    );
  }

  return (
    <SafeAreaView style={styles.container}>
      <View style={styles.header}>
        <Text style={styles.brand}>CHARGERSETU</Text>
        <Text style={styles.badge}>₹{Number(wallet?.balance || 0).toFixed(2)}</Text>
      </View>

      <ScrollView style={styles.body}>
        {tab === 'Stations' && (
          <View>
            <Text style={styles.heading}>Nearby Stations</Text>
            {stations.map((s) => (
              <View key={String(s.id)} style={styles.card}>
                <Text style={styles.title}>{String(s.name)}</Text>
                <Text style={styles.sub}>{String(s.city)} · {String(s.available_connectors)}/{String(s.total_connectors)} available · {String(s.max_power_kw)} kW</Text>
              </View>
            ))}
          </View>
        )}

        {tab === 'Scan QR' && (
          <View style={styles.card}>
            <Text style={styles.heading}>Scan / Enter Charger QR</Text>
            <TextInput style={styles.input} placeholder="Charger ID (e.g. CS-DC-001)" placeholderTextColor={theme.muted} value={qrInput} onChangeText={setQrInput} />
            <TouchableOpacity style={styles.primaryBtn} onPress={() => void mobileApi.scanCharger(qrInput.trim()).then(setScanned).catch((e) => setMessage(e.message))}>
              <Text style={styles.primaryText}>Lookup Charger</Text>
            </TouchableOpacity>
            {scanned && (
              <View style={{ marginTop: 12 }}>
                <Text style={styles.title}>{String(scanned.charger_id)} · {String(scanned.status)}</Text>
                <Text style={styles.sub}>{String(scanned.station_name)} · {String(scanned.power_kw)} kW</Text>
                <TextInput style={styles.input} placeholder="Amount (₹)" placeholderTextColor={theme.muted} value={amount} onChangeText={setAmount} keyboardType="numeric" />
                <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 6, marginBottom: 10 }}>
                  {['Wallet', 'UPI', 'Google Pay', 'PhonePe', 'Paytm', 'BHIM', 'Amazon Pay UPI', 'CRED UPI', 'Debit Card', 'Credit Card', 'Net Banking'].map((m) => (
                    <TouchableOpacity
                      key={m}
                      onPress={() => setPayMethod(m)}
                      style={{
                        paddingVertical: 6,
                        paddingHorizontal: 10,
                        borderRadius: 16,
                        borderWidth: 1,
                        borderColor: payMethod === m ? theme.accent : theme.border,
                        backgroundColor: payMethod === m ? theme.accent : 'transparent',
                      }}
                    >
                      <Text style={{ color: payMethod === m ? '#04120c' : theme.text, fontSize: 12, fontWeight: '600' }}>{m}</Text>
                    </TouchableOpacity>
                  ))}
                </View>
                <TouchableOpacity
                  style={styles.primaryBtn}
                  onPress={() =>
                    void mobileApi
                      .startSession({ charger_id: String(scanned.charger_id), connector_no: 1, billing_mode: 'amount', value: Number(amount || 100), payment_method: payMethod })
                      .then((r) => setMessage(String(r.message || 'Session started')))
                      .catch((e) => setMessage(e.message))
                  }
                >
                  <Text style={styles.primaryText}>Start Charging ({payMethod})</Text>
                </TouchableOpacity>
              </View>
            )}
            {!!message && <Text style={styles.sub}>{message}</Text>}
          </View>
        )}

        {tab === 'Sessions' && (
          <View>
            <Text style={styles.heading}>Charging History</Text>
            {history.map((h) => (
              <View key={String(h.transaction_id)} style={styles.card}>
                <Text style={styles.title}>{String(h.charger_id)} · {String(h.status)}</Text>
                <Text style={styles.sub}>{Number(h.energy_kwh || 0).toFixed(3)} kWh · ₹{Number(h.amount_inr || 0).toFixed(2)}</Text>
                {String(h.status) === 'Charging' && (
                  <TouchableOpacity style={styles.dangerBtn} onPress={() => void mobileApi.stopSession(String(h.transaction_id)).then(() => setMessage('Stop requested'))}>
                    <Text style={styles.primaryText}>Stop Charging</Text>
                  </TouchableOpacity>
                )}
              </View>
            ))}
          </View>
        )}

        {tab === 'Wallet' && (
          <View style={styles.card}>
            <Text style={styles.heading}>ChargerSetu Wallet</Text>
            <Text style={styles.balance}>₹{Number(wallet?.balance || 0).toFixed(2)}</Text>
            <Text style={styles.sub}>Added: ₹{Number(wallet?.added_total || 0).toFixed(2)} · Spent: ₹{Number(wallet?.spent_total || 0).toFixed(2)}</Text>
          </View>
        )}

        {tab === 'Profile' && (
          <View style={styles.card}>
            <Text style={styles.heading}>{String(profile?.full_name || 'Driver')}</Text>
            <Text style={styles.sub}>{String(profile?.mobile || '')} · {String(profile?.email || '')}</Text>
            <Text style={styles.sub}>Vehicle: {String(profile?.vehicle_make || '')} {String(profile?.vehicle_model || 'Not set')}</Text>
            <TouchableOpacity style={styles.dangerBtn} onPress={() => { void mobileApi.logout(); setMobileToken(''); setToken(''); }}>
              <Text style={styles.primaryText}>Logout</Text>
            </TouchableOpacity>
          </View>
        )}
      </ScrollView>

      <View style={styles.tabBar}>
        {(['Stations', 'Scan QR', 'Sessions', 'Wallet', 'Profile'] as Tab[]).map((t) => (
          <TouchableOpacity key={t} style={[styles.tabItem, tab === t && styles.tabActive]} onPress={() => setTab(t)}>
            <Text style={[styles.tabText, tab === t && { color: theme.accent }]}>{t}</Text>
          </TouchableOpacity>
        ))}
      </View>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: theme.canvas },
  header: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', padding: 16, borderBottomWidth: 1, borderBottomColor: theme.border },
  body: { flex: 1, padding: 16 },
  card: { backgroundColor: theme.surface, borderRadius: 12, padding: 16, marginBottom: 12, borderWidth: 1, borderColor: theme.border },
  brand: { color: theme.accent, fontWeight: '800', fontSize: 18, letterSpacing: 1 },
  badge: { color: theme.accent, fontWeight: '700', fontSize: 15 },
  heading: { color: theme.text, fontSize: 18, fontWeight: '700', marginBottom: 10 },
  title: { color: theme.text, fontSize: 15, fontWeight: '600' },
  sub: { color: theme.muted, fontSize: 13, marginTop: 4 },
  balance: { color: theme.accent, fontSize: 32, fontWeight: '800', marginVertical: 8 },
  input: { backgroundColor: theme.elevated, color: theme.text, borderRadius: 8, padding: 12, marginTop: 10, borderWidth: 1, borderColor: theme.border },
  primaryBtn: { backgroundColor: theme.accent, borderRadius: 8, padding: 12, alignItems: 'center', marginTop: 14 },
  dangerBtn: { backgroundColor: theme.danger, borderRadius: 8, padding: 10, alignItems: 'center', marginTop: 10 },
  primaryText: { color: '#051018', fontWeight: '700' },
  link: { color: theme.accent, textAlign: 'center', marginTop: 14 },
  error: { color: theme.danger, marginTop: 8 },
  tabBar: { flexDirection: 'row', borderTopWidth: 1, borderTopColor: theme.border, backgroundColor: theme.surface },
  tabItem: { flex: 1, paddingVertical: 12, alignItems: 'center' },
  tabActive: { borderTopWidth: 2, borderTopColor: theme.accent },
  tabText: { color: theme.muted, fontSize: 12, fontWeight: '600' },
});

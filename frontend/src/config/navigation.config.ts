import type { LucideIcon } from 'lucide-react';
import { Activity, BadgeIndianRupee, BarChart3, BatteryCharging, Bot, BriefcaseBusiness, ContactRound, Cpu, LayoutGrid, MessageCircle, Radio, Settings, Shield, Users, Wallet, Wrench } from 'lucide-react';

export type NavLink = { label: string; path: string; icon?: LucideIcon; locked?: boolean; children?: NavLink[] };
export const navigation: NavLink[] = [
  { label: 'Overview', path: '/overview', icon: LayoutGrid },
  { label: 'Analytics', path: '/analytics', icon: BarChart3 },
  { label: 'Partners', path: '/partners', icon: BriefcaseBusiness, children: [
    { label: 'Partner Directory', path: '/partners' },
    { label: 'Settlements & Reports', path: '/business/settlements' },
    { label: 'OCPI Roaming', path: '/business/ocpi' },
  ] },
  { label: 'Stations', path: '/stations', icon: Activity },
  { label: 'Chargers', path: '/chargers', icon: BatteryCharging },
  { label: 'UPI', path: '/upi/sessions', icon: BadgeIndianRupee, children: [
    { label: 'Charging Sessions', path: '/upi/sessions' },
    { label: 'Payments & Recon', path: '/business/payments' },
    { label: 'Tariffs', path: '/upi/tariffs' },
    { label: 'Tariff Schedules & Invoices', path: '/upi/schedules' },
  ] },
  { label: 'RFID Users', path: '/rfid', icon: ContactRound },
  { label: 'OCPP 1.6 Ops', path: '/ocpp', icon: Radio },
  {
    label: 'EV & Hardware',
    path: '/upgrade/power-allocation',
    icon: Cpu,
    children: [
      { label: 'Power Allocation', path: '/upgrade/power-allocation' },
      { label: 'EV Database', path: '/upgrade/ev-database' },
      { label: 'Vehicle Compatibility', path: '/upgrade/compatibility' },
      { label: 'Firmware Management', path: '/upgrade/firmware' },
      { label: 'Charger Capabilities', path: '/upgrade/capabilities' },
      { label: 'Hardware History', path: '/upgrade/hardware-history' },
    ],
  },
  { label: 'Tickets', path: '/tickets', icon: Wrench },
  { label: 'WhatsApp', path: '/whatsapp/templates', icon: MessageCircle, children: [
    { label: 'Templates', path: '/whatsapp/templates' },
    { label: 'Send Message', path: '/whatsapp/send' },
  ] },
  { label: 'Wallets', path: '/wallets', icon: Wallet },
  { label: 'Customers', path: '/customers', icon: Users },
  { label: 'Team & Roles', path: '/team', icon: Shield },
  { label: 'Settings', path: '/settings', icon: Settings },
  { label: 'AI Assistant', path: '/assistant', icon: Bot },
];

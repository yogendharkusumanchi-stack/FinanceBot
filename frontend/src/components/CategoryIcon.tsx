import {
  Briefcase,
  Car,
  CircleEllipsis,
  Film,
  GraduationCap,
  HeartPulse,
  HelpCircle,
  Home,
  Landmark,
  Laptop,
  Plane,
  Repeat,
  RotateCcw,
  ShoppingBag,
  TrendingUp,
  Utensils,
  Zap,
} from 'lucide-react';

interface CategoryIconProps {
  category: string;
  size?: number;
}

export function CategoryIcon({ category, size = 13 }: CategoryIconProps) {
  switch (category) {
    case 'Food and Dining':
      return <Utensils size={size} aria-hidden="true" />;
    case 'Transportation':
      return <Car size={size} aria-hidden="true" />;
    case 'Shopping':
      return <ShoppingBag size={size} aria-hidden="true" />;
    case 'Entertainment':
      return <Film size={size} aria-hidden="true" />;
    case 'Healthcare':
      return <HeartPulse size={size} aria-hidden="true" />;
    case 'Education':
      return <GraduationCap size={size} aria-hidden="true" />;
    case 'Bills and Utilities':
      return <Zap size={size} aria-hidden="true" />;
    case 'Rent':
      return <Home size={size} aria-hidden="true" />;
    case 'Subscriptions':
      return <Repeat size={size} aria-hidden="true" />;
    case 'Travel':
      return <Plane size={size} aria-hidden="true" />;
    case 'Financial':
      return <Landmark size={size} aria-hidden="true" />;
    case 'Salary':
      return <Briefcase size={size} aria-hidden="true" />;
    case 'Freelance Income':
      return <Laptop size={size} aria-hidden="true" />;
    case 'Refund / Reversal':
      return <RotateCcw size={size} aria-hidden="true" />;
    case 'Other Income':
      return <TrendingUp size={size} aria-hidden="true" />;
    case 'Needs Review':
      return <HelpCircle size={size} aria-hidden="true" />;
    default:
      return <CircleEllipsis size={size} aria-hidden="true" />;
  }
}

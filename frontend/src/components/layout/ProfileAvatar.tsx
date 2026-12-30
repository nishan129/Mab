export function ProfileAvatar({ size = 24, className = '' }: { size?: number; className?: string }) {
  return (
    <img
      src="/images/profile-avatar.webp"
      alt=""
      width={size}
      height={size}
      className={`shrink-0 rounded-full object-cover ${className}`}
    />
  );
}

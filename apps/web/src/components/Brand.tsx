import Image from "next/image";

export function Brand() {
  return (
    <span className="inline-flex items-center gap-2 text-[23px] font-semibold leading-none tracking-[-0.055em] text-charcoal">
      <Image src="/icon.svg" alt="" width={38} height={38} unoptimized />
      <span className="font-display">
        Recall<i className="text-forest">OS</i>
      </span>
    </span>
  );
}

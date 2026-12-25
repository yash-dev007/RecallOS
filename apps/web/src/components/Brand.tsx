import Image from "next/image";

export function Brand() {
  return (
    <span className="inline-flex items-center gap-2 text-[23px] font-semibold leading-none tracking-[-0.055em] text-[#122343]">
      <Image src="/icon.svg" alt="" width={38} height={38} unoptimized />
      <span style={{ fontFamily: 'Georgia, "Times New Roman", serif' }}>
        Recall<i className="text-[#174fc1]">OS</i>
      </span>
    </span>
  );
}

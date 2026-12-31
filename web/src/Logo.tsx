/** A map pin with a spark in it: a place, found by an assistant. The same drawing as the favicon. */
export function Logo() {
  return (
    <span className="logo">
      <svg viewBox="0 0 48 48" width="38" height="38" aria-hidden="true">
        <rect width="48" height="48" rx="13" fill="#35195c" />
        <path
          d="M24 8c-7.2 0-13 5.600-13 12.600C11 30 24 41 24 41s13-11 13-20.400C37 13.600 31.200 8 24 8z"
          fill="#fff"
        />
        <path
          d="M24 12.500l2.300 5.900 5.900 2.300-5.900 2.300-2.300 5.900-2.300-5.900-5.900-2.300 5.900-2.300z"
          fill="#f2b134"
        />
      </svg>
      <span>
        TravelMind<b> AI</b>
      </span>
    </span>
  );
}

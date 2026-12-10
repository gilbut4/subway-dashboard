
@st.cache_data(ttl=3600)
def load_time_data():
    """시간대별 데이터를 벡터화 방식으로 빠르게 처리"""

    df = read_csv_url(TIME_URL)

    # 기본 컬럼 찾기
    month_col = find_column(df, ["사용월", "년월", "월"])
    line_col = find_column(df, ["호선명", "호선", "노선명"])
    station_col = find_column(
        df, ["지하철역", "역명", "역"]
    )

    if month_col is None or line_col is None or station_col is None:
        raise ValueError(
            f"시간대별 CSV의 기본 컬럼을 찾지 못했습니다. "
            f"현재 컬럼: {list(df.columns)}"
        )

    # 승차·하차 컬럼 자동 탐색
    time_cols = [
        c for c in df.columns
        if "승차" in str(c) or "하차" in str(c)
    ]

    if not time_cols:
        raise ValueError(
            f"시간대별 승하차 컬럼을 찾지 못했습니다. "
            f"현재 컬럼: {list(df.columns)}"
        )

    # 기본 데이터 정리
    base = df[[month_col, line_col, station_col] + time_cols].copy()

    base = base.rename(columns={
        month_col: "월",
        line_col: "호선",
        station_col: "역"
    })

    base["월"] = normalize_month(base["월"])
    base["호선"] = normalize_line(base["호선"])
    base["역"] = base["역"].apply(clean_station)

    base = base.dropna(subset=["월", "호선"])
    base = base[
        base["호선"].isin(list("123456789"))
        & (base["역"] != "")
    ].copy()

    # 시간대별 컬럼을 세로 형태로 변환
    long_df = base.melt(
        id_vars=["월", "호선", "역"],
        value_vars=time_cols,
        var_name="항목",
        value_name="인원"
    )

    # 승차/하차 구분
    long_df["구분"] = long_df["항목"].astype(str).str.extract(
        r"(승차|하차)"
    )

    # 시간대 이름 정리
    long_df["시간대"] = (
        long_df["항목"]
        .astype(str)
        .str.replace(r"\s*(승차|하차)\s*인원?", "", regex=True)
        .str.strip()
    )

    # 숫자 변환
    long_df["인원"] = clean_number(long_df["인원"])

    # 시간대 순서 추출
    long_df["시간순서"] = pd.to_numeric(
        long_df["시간대"].str.extract(r"(\d{1,2})")[0],
        errors="coerce"
    )

    long_df = long_df.dropna(
        subset=["구분", "시간순서"]
    )

    # 승차와 하차를 각각 컬럼으로 변환
    result = (
        long_df.pivot_table(
            index=["월", "호선", "역", "시간순서", "시간대"],
            columns="구분",
            values="인원",
            aggfunc="sum",
            fill_value=0
        )
        .reset_index()
    )

    result.columns.name = None

    for col in ["승차", "하차"]:
        if col not in result.columns:
            result[col] = 0

    result["시간순서"] = result["시간순서"].astype(int)

    result = result[
        ["월", "호선", "역", "시간순서", "시간대", "승차", "하차"]
    ]

    return result

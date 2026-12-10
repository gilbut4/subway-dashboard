
import re
from io import BytesIO

import requests
import pandas as pd
import streamlit as st
import plotly.express as px


# ==================================================
# 1. 기본 설정
# ==================================================

st.set_page_config(
    page_title="서울 지하철 데이터 대시보드",
    page_icon="🚇",
    layout="wide"
)

PAY_URL = "https://raw.githubusercontent.com/greatsong/modudata/main/data/subway_pay.csv"
TIME_URL = "https://raw.githubusercontent.com/greatsong/modudata/main/data/subway_time.csv"

st.title("🚇 서울 지하철 데이터 대시보드")
st.caption("서울 지하철 1~9호선 | 월별 이용객 데이터 분석")


# ==================================================
# 2. 공통 함수
# ==================================================

def clean_station(value):
    if pd.isna(value):
        return ""

    return re.sub(r"\s*\([^)]*\)", "", str(value)).strip()


def clean_number(series):
    return pd.to_numeric(
        series.astype(str)
        .str.replace(",", "", regex=False)
        .str.replace("명", "", regex=False)
        .str.strip(),
        errors="coerce"
    ).fillna(0)


def normalize_month(series):
    values = series.astype(str).str.strip()

    values = values.str.replace(r"\.0$", "", regex=True)

    values = values.str.replace(
        r"^(\d{4})(\d{2})$",
        r"\1-\2",
        regex=True
    )

    values = values.str.replace(
        r"^(\d{4})-(\d{2})-\d{2}$",
        r"\1-\2",
        regex=True
    )

    return pd.to_datetime(
        values,
        format="%Y-%m",
        errors="coerce"
    )


def normalize_line(series):
    return series.astype(str).str.extract(
        r"([1-9])\s*호선",
        expand=False
    )


def find_column(df, candidates):

    def normalize(value):
        return re.sub(
            r"[\s_\-]",
            "",
            str(value)
        ).lower()

    columns = {
        normalize(c): c
        for c in df.columns
    }

    for candidate in candidates:
        key = normalize(candidate)

        if key in columns:
            return columns[key]

    return None


# ==================================================
# 3. CSV 다운로드 및 캐시
# ==================================================

@st.cache_data(ttl=3600)
def download_csv(url):

    response = requests.get(
        url,
        timeout=60
    )

    response.raise_for_status()

    return response.content


@st.cache_data(ttl=3600)
def read_csv(url):

    content = download_csv(url)

    for encoding in ["utf-8-sig", "cp949", "euc-kr"]:

        try:
            return pd.read_csv(
                BytesIO(content),
                encoding=encoding,
                low_memory=False
            )

        except UnicodeDecodeError:
            continue

    raise ValueError("CSV 인코딩 오류")


# ==================================================
# 4. 유무임 승하차 데이터
# ==================================================

@st.cache_data(ttl=3600)
def load_pay_data():

    df = read_csv(PAY_URL)

    # 실제 CSV 컬럼명에 맞춰 탐색
    month_col = find_column(
        df, ["사용월"]
    )

    line_col = find_column(
        df, ["호선명"]
    )

    station_col = find_column(
        df, ["지하철역", "역명", "역"]
    )

    paid_in = find_column(
        df, ["유임승차인원", "유임승차"]
    )

    free_in = find_column(
        df, ["무임승차인원", "무임승차"]
    )

    paid_out = find_column(
        df, ["유임하차인원", "유임하차"]
    )

    free_out = find_column(
        df, ["무임하차인원", "무임하차"]
    )

    required = [
        month_col,
        line_col,
        station_col,
        paid_in,
        free_in,
        paid_out,
        free_out
    ]

    if any(x is None for x in required):

        raise ValueError(
            "유무임 데이터 컬럼을 찾지 못했습니다.\n"
            f"실제 컬럼: {df.columns.tolist()}"
        )

    result = pd.DataFrame({

        "월": normalize_month(df[month_col]),

        "호선": normalize_line(df[line_col]),

        "역": df[station_col].apply(clean_station),

        "유임승차": clean_number(df[paid_in]),

        "무임승차": clean_number(df[free_in]),

        "유임하차": clean_number(df[paid_out]),

        "무임하차": clean_number(df[free_out])

    })

    result = result.dropna(
        subset=["월", "호선"]
    )

    result = result[
        result["호선"].isin(list("123456789"))
        & (result["역"] != "")
    ].copy()

    return result


# ==================================================
# 5. 시간대별 승하차 데이터
# ==================================================

@st.cache_data(ttl=3600)
def load_time_data():

    content = download_csv(TIME_URL)

    df = None

    # CSV 헤더 형식 자동 탐색
    for encoding in ["utf-8-sig", "cp949", "euc-kr"]:

        try:
            df = pd.read_csv(
                BytesIO(content),
                encoding=encoding,
                low_memory=False
            )
            break

        except UnicodeDecodeError:
            continue

    if df is None:
        raise ValueError("시간대별 CSV를 읽을 수 없습니다.")

    # 시간대 컬럼 자동 탐색
    time_columns = []

    for col in df.columns:

        name = str(col)

        hour = re.search(
            r"(\d{1,2})\s*시",
            name
        )

        direction = re.search(
            r"(승차|하차)",
            name
        )

        if hour and direction:

            time_columns.append({
                "column": col,
                "hour": int(hour.group(1)),
                "direction": direction.group(1)
            })

    # 단일 헤더에서 찾지 못한 경우 2단 헤더로 재시도
    if not time_columns:

        for encoding in ["utf-8-sig", "cp949", "euc-kr"]:

            try:
                df = pd.read_csv(
                    BytesIO(content),
                    encoding=encoding,
                    header=[0, 1],
                    low_memory=False
                )
                break

            except UnicodeDecodeError:
                continue

        flattened = []

        for col in df.columns:

            if isinstance(col, tuple):
                name = " ".join(
                    str(x) for x in col
                    if str(x) != "nan"
                )
            else:
                name = str(col)

            flattened.append(name)

        df.columns = flattened

        for col in df.columns:

            hour = re.search(
                r"(\d{1,2})\s*시",
                str(col)
            )

            direction = re.search(
                r"(승차|하차)",
                str(col)
            )

            if hour and direction:

                time_columns.append({
                    "column": col,
                    "hour": int(hour.group(1)),
                    "direction": direction.group(1)
                })

    month_col = find_column(
        df, ["사용월", "년월"]
    )

    line_col = find_column(
        df, ["호선명", "호선"]
    )

    station_col = find_column(
        df, ["지하철역", "역명", "역"]
    )

    if any(
        x is None
        for x in [month_col, line_col, station_col]
    ):

        raise ValueError(
            "시간대별 기본 컬럼을 찾지 못했습니다.\n"
            f"실제 컬럼: {df.columns.tolist()}"
        )

    if not time_columns:

        raise ValueError(
            "시간대 승차/하차 컬럼을 찾지 못했습니다.\n"
            f"실제 컬럼: {df.columns.tolist()}"
        )

    # 필요한 데이터 구성
    base = pd.DataFrame({

        "월": normalize_month(df[month_col]),

        "호선": normalize_line(df[line_col]),

        "역": df[station_col].apply(clean_station)

    })

    # 시간대별 데이터 세로 변환
    records = []

    for item in time_columns:

        records.append(
            pd.DataFrame({

                "월": base["월"],

                "호선": base["호선"],

                "역": base["역"],

                "시간순서": item["hour"],

                "시간대": f"{item['hour']}시",

                "구분": item["direction"],

                "인원": clean_number(
                    df[item["column"]]
                )

            })
        )

    long_df = pd.concat(
        records,
        ignore_index=True
    )

    long_df = long_df.dropna(
        subset=["월", "호선"]
    )

    long_df = long_df[
        long_df["호선"].isin(list("123456789"))
        & (long_df["역"] != "")
    ].copy()

    # 승차 / 하차 분리
    result = long_df.pivot_table(
        index=[
            "월",
            "호선",
            "역",
            "시간순서",
            "시간대"
        ],
        columns="구분",
        values="인원",
        aggfunc="sum",
        fill_value=0
    ).reset_index()

    result.columns.name = None

    for col in ["승차", "하차"]:

        if col not in result.columns:
            result[col] = 0

    return result[
        [
            "월",
            "호선",
            "역",
            "시간순서",
            "시간대",
            "승차",
            "하차"
        ]
    ]


# ==================================================
# 6. 데이터 로딩
# ==================================================

try:

    with st.spinner("🚇 데이터를 불러오는 중입니다..."):

        pay = load_pay_data()

        time_data = load_time_data()

    latest_pay = pay["월"].max()

    latest_time = time_data["월"].max()

    if pd.isna(latest_pay) or pd.isna(latest_time):

        raise ValueError("데이터에 유효한 월 정보가 없습니다.")

except Exception as e:

    st.error("데이터 로딩에 실패했습니다.")

    st.exception(e)

    st.stop()


# ==================================================
# 7. 탭 구성
# ==================================================

tab1, tab2, tab3 = st.tabs([
    "🏆 무임 비율 순위",
    "⏰ 시간대별 1위",
    "📈 10년 변화"
])


# ==================================================
# TAB 1. 무임 비율 순위
# ==================================================

with tab1:

    st.subheader("🏆 무임 승하차 비율 순위")

    st.caption(
        f"분석 기준: {latest_pay:%Y년 %m월}"
    )

    col1, col2 = st.columns(2)

    with col1:

        top_n = st.slider(
            "상위 몇 개 역을 표시할까요?",
            5, 50, 10, 5,
            key="top_n"
        )

    with col2:

        merge_transfer = st.checkbox(
            "환승역 통합하기",
            value=True
        )

    df = pay[
        pay["월"] == latest_pay
    ].copy()

    group_cols = (
        ["역"] if merge_transfer
        else ["호선", "역"]
    )

    ranking = df.groupby(
        group_cols,
        as_index=False
    )[
        [
            "유임승차",
            "유임하차",
            "무임승차",
            "무임하차"
        ]
    ].sum()

    ranking["전체승하차"] = (
        ranking["유임승차"]
        + ranking["유임하차"]
        + ranking["무임승차"]
        + ranking["무임하차"]
    )

    ranking["무임승하차"] = (
        ranking["무임승차"]
        + ranking["무임하차"]
    )

    ranking["무임비율"] = (
        ranking["무임승하차"]
        / ranking["전체승하차"].replace(0, float("nan"))
        * 100
    )

    ranking = ranking.dropna(
        subset=["무임비율"]
    )

    ranking = ranking.nlargest(
        top_n,
        "무임비율"
    ).copy()

    if merge_transfer:

        ranking["역 표시"] = ranking["역"]

    else:

        ranking["역 표시"] = (
            ranking["호선"] + "호선 · " + ranking["역"]
        )

    if not ranking.empty:

        col1, col2 = st.columns(2)

        col1.metric(
            "분석 역 개수",
            f"{len(ranking):,}개"
        )

        col2.metric(
            "최고 무임 비율",
            f"{ranking['무임비율'].max():.2f}%"
        )

        fig = px.bar(
            ranking.sort_values("무임비율"),
            x="무임비율",
            y="역 표시",
            orientation="h",
            text=ranking.sort_values(
                "무임비율"
            )["무임비율"].map(
                lambda x: f"{x:.2f}%"
            ),
            title="무임 비율 TOP",
            labels={
                "무임비율": "무임 비율(%)",
                "역 표시": "역"
            }
        )

        fig.update_layout(
            height=max(450, len(ranking) * 38)
        )

        st.plotly_chart(
            fig,
            use_container_width=True
        )

        display = ranking[
            [
                "역 표시",
                "유임승차",
                "유임하차",
                "무임승차",
                "무임하차",
                "무임비율"
            ]
        ].copy()

        display.columns = [
            "역",
            "유임 승차",
            "유임 하차",
            "무임 승차",
            "무임 하차",
            "무임 비율(%)"
        ]

        st.dataframe(
            display,
            use_container_width=True,
            hide_index=True
        )

    else:

        st.warning("데이터가 없습니다.")


# ==================================================
# TAB 2. 시간대별 1위
# ==================================================

with tab2:

    st.subheader("⏰ 시간대별 승차·하차 1위")

    st.caption(
        f"분석 기준: {latest_time:%Y년 %m월}"
    )

    df = time_data[
        time_data["월"] == latest_time
    ].copy()

    # 환승역 합산
    station_data = df.groupby(
        ["시간순서", "시간대", "역"],
        as_index=False
    )[["승차", "하차"]].sum()

    hours = (
        station_data[
            ["시간순서", "시간대"]
        ]
        .drop_duplicates()
        .sort_values("시간순서")
        .reset_index(drop=True)
    )

    if not hours.empty:

        hour_index = st.slider(
            "분석할 시간대",
            0,
            len(hours) - 1,
            min(8, len(hours) - 1)
        )

        selected_hour = hours.iloc[hour_index]

        selected_data = station_data[
            station_data["시간순서"]
            == selected_hour["시간순서"]
        ]

        top_in = selected_data.loc[
            selected_data["승차"].idxmax()
        ]

        top_out = selected_data.loc[
            selected_data["하차"].idxmax()
        ]

        st.markdown(
            f"### 🕒 {selected_hour['시간대']} 기준"
        )

        col1, col2 = st.columns(2)

        with col1:

            st.markdown("#### 🚉 승차 1위")

            st.metric(
                top_in["역"],
                f"{top_in['승차']:,.0f}명"
            )

        with col2:

            st.markdown("#### 🚉 하차 1위")

            st.metric(
                top_out["역"],
                f"{top_out['하차']:,.0f}명"
            )

        col1, col2 = st.columns(2)

        with col1:

            top10 = selected_data.nlargest(
                10, "승차"
            ).sort_values("승차")

            fig = px.bar(
                top10,
                x="승차",
                y="역",
                orientation="h",
                title="승차 TOP 10"
            )

            st.plotly_chart(
                fig,
                use_container_width=True
            )

        with col2:

            top10 = selected_data.nlargest(
                10, "하차"
            ).sort_values("하차")

            fig = px.bar(
                top10,
                x="하차",
                y="역",
                orientation="h",
                title="하차 TOP 10"
            )

            st.plotly_chart(
                fig,
                use_container_width=True
            )

    else:

        st.warning("시간대별 데이터가 없습니다.")


# ==================================================
# TAB 3. 10년 변화
# ==================================================

with tab3:

    st.subheader("📈 역별 월간 유동 인구 변화")

    st.caption(
        "승차 인원과 하차 인원을 합산한 월별 유동 인구"
    )

    stations = sorted(
        time_data["역"].dropna().unique().tolist()
    )

    if stations:

        default_index = (
            stations.index("강남")
            if "강남" in stations
            else 0
        )

        selected_station = st.selectbox(
            "분석할 역 선택",
            stations,
            index=default_index
        )

        station_data = time_data[
            time_data["역"] == selected_station
        ].copy()

        station_month = station_data.groupby(
            "월",
            as_index=False
        )[["승차", "하차"]].sum()

        station_month["유동인구"] = (
            station_month["승차"]
            + station_month["하차"]
        )

        station_month = station_month.sort_values(
            "월"
        )

        last_month = station_month["월"].max()

        start_month = (
            last_month - pd.DateOffset(years=10)
        )

        station_month = station_month[
            station_month["월"] >= start_month
        ].copy()

        if not station_month.empty:

            col1, col2, col3 = st.columns(3)

            col1.metric(
                "선택 역",
                selected_station
            )

            col2.metric(
                "분석 시작",
                station_month["월"].min().strftime("%Y-%m")
            )

            col3.metric(
                "분석 종료",
                station_month["월"].max().strftime("%Y-%m")
            )

            fig = px.line(
                station_month,
                x="월",
                y="유동인구",
                markers=True,
                title=f"{selected_station}역 월별 유동 인구",
                labels={
                    "월": "연월",
                    "유동인구": "유동 인구(명)"
                }
            )

            fig.update_layout(
                hovermode="x unified"
            )

            st.plotly_chart(
                fig,
                use_container_width=True
            )

            fig2 = px.line(
                station_month,
                x="월",
                y=["승차", "하차"],
                markers=True,
                title="월별 승차·하차 비교"
            )

            fig2.update_layout(
                hovermode="x unified"
            )

            st.plotly_chart(
                fig2,
                use_container_width=True
            )

            display = station_month.copy()

            display["월"] = (
                display["월"].dt.strftime("%Y-%m")
            )

            display.columns = [
                "월",
                "승차 인원",
                "하차 인원",
                "유동 인구"
            ]

            st.dataframe(
                display,
                use_container_width=True,
                hide_index=True
            )

        else:

            st.warning("선택한 역의 데이터가 없습니다.")

    else:

        st.warning("역 데이터가 없습니다.")


# ==================================================
# 8. 하단 정보
# ==================================================

st.divider()

st.caption(
    "데이터 출처: greatsong/modudata GitHub | "
    "서울 지하철 1~9호선 | "
    "데이터 캐시: 1시간"
)

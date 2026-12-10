
import re
from io import BytesIO

import requests
import pandas as pd
import streamlit as st
import plotly.express as px


# =====================================================
# 1. 페이지 설정
# =====================================================

st.set_page_config(
    page_title="서울 지하철 데이터 대시보드",
    page_icon="🚇",
    layout="wide"
)

PAY_URL = "https://raw.githubusercontent.com/greatsong/modudata/main/data/subway_pay.csv"
TIME_URL = "https://raw.githubusercontent.com/greatsong/modudata/main/data/subway_time.csv"

st.title("🚇 서울 지하철 데이터 대시보드")
st.caption("서울 지하철 1~9호선 | 월별 이용객 데이터 분석")


# =====================================================
# 2. 공통 함수
# =====================================================

def find_column(df, candidates):
    """컬럼명 자동 탐색"""

    def normalize(value):
        return re.sub(r"[\s_\-]", "", str(value)).lower()

    columns = {normalize(c): c for c in df.columns}

    for candidate in candidates:
        key = normalize(candidate)
        if key in columns:
            return columns[key]

    return None


def clean_station(value):
    """역명 괄호 및 괄호 안 부제 제거"""

    if pd.isna(value):
        return ""

    return re.sub(r"\s*\([^)]*\)", "", str(value)).strip()


def clean_number(series):
    """숫자형 변환"""

    return pd.to_numeric(
        series.astype(str)
        .str.replace(",", "", regex=False)
        .str.replace("명", "", regex=False)
        .str.strip(),
        errors="coerce"
    ).fillna(0)


def normalize_month(series):
    """YYYYMM, YYYY-MM, YYYY-MM-DD 형식 처리"""

    values = (
        series.astype(str)
        .str.strip()
        .str.replace(r"\.0$", "", regex=True)
    )

    values = values.str.replace(
        r"^(\d{4})(\d{2})$",
        r"\1-\2",
        regex=True
    )

    values = values.str.replace(
        r"^(\d{4}-\d{2})-\d{2}$",
        r"\1",
        regex=True
    )

    return pd.to_datetime(
        values,
        format="%Y-%m",
        errors="coerce"
    )


def normalize_line(series):
    """1~9호선만 추출"""

    values = series.astype(str).str.strip()

    return values.str.extract(
        r"([1-9])호선",
        expand=False
    )


# =====================================================
# 3. CSV 다운로드 및 캐시
# =====================================================

@st.cache_data(ttl=3600, show_spinner="CSV 데이터를 다운로드하고 있습니다...")
def download_csv(url):
    """GitHub에서 CSV를 다운로드하고 캐시"""

    response = requests.get(
        url,
        timeout=60
    )

    response.raise_for_status()

    content = response.content

    for encoding in ["utf-8-sig", "cp949", "euc-kr"]:
        try:
            return pd.read_csv(
                BytesIO(content),
                encoding=encoding,
                low_memory=False
            )
        except UnicodeDecodeError:
            continue

    raise ValueError("CSV 인코딩을 확인할 수 없습니다.")


# =====================================================
# 4. 유무임 승하차 데이터
# =====================================================

@st.cache_data(ttl=3600)
def load_pay_data():

    df = download_csv(PAY_URL)

    month_col = find_column(
        df, ["사용월", "년월", "월"]
    )

    line_col = find_column(
        df, ["호선명", "호선", "노선명"]
    )

    station_col = find_column(
        df, ["역명", "역", "지하철역"]
    )

    paid_in = find_column(
        df, ["유임승차", "유료승차"]
    )

    paid_out = find_column(
        df, ["유임하차", "유료하차"]
    )

    free_in = find_column(
        df, ["무임승차", "무료승차"]
    )

    free_out = find_column(
        df, ["무임하차", "무료하차"]
    )

    required = [
        month_col,
        line_col,
        station_col,
        paid_in,
        paid_out,
        free_in,
        free_out
    ]

    if any(col is None for col in required):
        raise ValueError(
            "유무임 데이터의 컬럼을 찾지 못했습니다.\n"
            f"실제 컬럼: {df.columns.tolist()}"
        )

    result = pd.DataFrame({
        "월": normalize_month(df[month_col]),
        "호선": normalize_line(df[line_col]),
        "역": df[station_col].apply(clean_station),
        "유임승차": clean_number(df[paid_in]),
        "유임하차": clean_number(df[paid_out]),
        "무임승차": clean_number(df[free_in]),
        "무임하차": clean_number(df[free_out])
    })

    result = result.dropna(
        subset=["월", "호선"]
    )

    result = result[
        result["호선"].isin(list("123456789"))
        & (result["역"] != "")
    ].copy()

    result["전체승하차"] = (
        result["유임승차"]
        + result["유임하차"]
        + result["무임승차"]
        + result["무임하차"]
    )

    result["무임승하차"] = (
        result["무임승차"]
        + result["무임하차"]
    )

    return result


# =====================================================
# 5. 시간대별 승하차 데이터
# =====================================================

@st.cache_data(ttl=3600)
def load_time_data():

    df = download_csv(TIME_URL)

    month_col = find_column(
        df, ["사용월", "년월", "월"]
    )

    line_col = find_column(
        df, ["호선명", "호선", "노선명"]
    )

    station_col = find_column(
        df, ["지하철역", "역명", "역"]
    )

    if any(
        col is None
        for col in [month_col, line_col, station_col]
    ):
        raise ValueError(
            "시간대별 데이터의 기본 컬럼을 찾지 못했습니다.\n"
            f"실제 컬럼: {df.columns.tolist()}"
        )

    # 시간대별 승차/하차 컬럼 탐색
    time_columns = []

    for col in df.columns:

        name = str(col).strip()

        direction = re.search(
            r"(승차|하차)\s*$",
            name
        )

        hour = re.search(
            r"(\d{1,2})\s*시",
            name
        )

        if direction and hour:
            time_columns.append(col)

    if not time_columns:
        raise ValueError(
            "시간대별 승차/하차 컬럼을 찾지 못했습니다.\n"
            f"실제 컬럼: {df.columns.tolist()}"
        )

    # 필요한 컬럼만 선택
    base = df[
        [month_col, line_col, station_col] + time_columns
    ].copy()

    base = base.rename(columns={
        month_col: "월",
        line_col: "호선",
        station_col: "역"
    })

    base["월"] = normalize_month(base["월"])
    base["호선"] = normalize_line(base["호선"])
    base["역"] = base["역"].apply(clean_station)

    base = base.dropna(
        subset=["월", "호선"]
    )

    base = base[
        base["호선"].isin(list("123456789"))
        & (base["역"] != "")
    ].copy()

    # 넓은 형태의 데이터를 세로 형태로 변환
    long_df = base.melt(
        id_vars=["월", "호선", "역"],
        value_vars=time_columns,
        var_name="항목",
        value_name="인원"
    )

    # 승차/하차 구분
    long_df["구분"] = long_df["항목"].str.extract(
        r"(승차|하차)\s*$"
    )

    # 시간대 이름 추출
    long_df["시간순서"] = pd.to_numeric(
        long_df["항목"].str.extract(
            r"(\d{1,2})\s*시"
        )[0],
        errors="coerce"
    )

    long_df["시간대"] = (
        long_df["항목"]
        .str.extract(r"(\d{1,2}\s*시[^ ]*)")[0]
        .fillna(long_df["항목"])
        .str.replace(r"\s*(승차|하차)$", "", regex=True)
    )

    long_df["인원"] = clean_number(
        long_df["인원"]
    )

    long_df = long_df.dropna(
        subset=["구분", "시간순서"]
    )

    # 승차와 하차를 각각 별도 컬럼으로 변환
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

    result["시간순서"] = result["시간순서"].astype(int)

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


# =====================================================
# 6. 데이터 로딩
# =====================================================

try:

    with st.spinner("서울 지하철 데이터를 불러오는 중입니다..."):

        pay = load_pay_data()
        time_data = load_time_data()

    latest_pay = pay["월"].max()
    latest_time = time_data["월"].max()

    if pd.isna(latest_pay) or pd.isna(latest_time):
        raise ValueError("데이터의 월 정보가 비어 있습니다.")

except Exception as e:

    st.error("데이터 로딩에 실패했습니다.")
    st.exception(e)

    st.info(
        "앱 메뉴의 Manage app → Logs에서 "
        "오류 내용을 추가로 확인할 수 있습니다."
    )

    st.stop()


# =====================================================
# 7. 탭 구성
# =====================================================

tab1, tab2, tab3 = st.tabs([
    "🏆 무임 비율 순위",
    "⏰ 시간대별 1위",
    "📈 10년 변화"
])


# =====================================================
# TAB 1. 무임 비율 순위
# =====================================================

with tab1:

    st.subheader("🏆 무임 승하차 비율 순위")

    st.caption(
        f"분석 기준: {latest_pay:%Y년 %m월}"
    )

    col1, col2 = st.columns(2)

    with col1:

        top_n = st.slider(
            "상위 몇 개 역을 표시할까요?",
            min_value=5,
            max_value=50,
            value=10,
            step=5
        )

    with col2:

        merge_transfer = st.checkbox(
            "환승역 통합하기",
            value=True
        )

    df = pay[
        pay["월"] == latest_pay
    ].copy()

    # 환승역 통합 여부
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
        / ranking["전체승하차"].replace(0, pd.NA)
        * 100
    )

    ranking = ranking.dropna(
        subset=["무임비율"]
    )

    ranking = ranking.sort_values(
        "무임비율",
        ascending=False
    ).head(top_n).copy()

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

        chart_data = ranking.sort_values(
            "무임비율"
        )

        fig = px.bar(
            chart_data,
            x="무임비율",
            y="역 표시",
            orientation="h",
            text=chart_data["무임비율"].map(
                lambda x: f"{x:.2f}%"
            ),
            title="무임 승하차 비율 TOP 순위",
            labels={
                "무임비율": "무임 비율(%)",
                "역 표시": "역"
            }
        )

        fig.update_layout(
            height=max(450, len(ranking) * 38),
            showlegend=False
        )

        st.plotly_chart(
            fig,
            use_container_width=True
        )

        st.markdown("#### 순위 상세 데이터")

        display_df = ranking[
            [
                "역 표시",
                "유임승차",
                "유임하차",
                "무임승차",
                "무임하차",
                "무임비율"
            ]
        ].copy()

        display_df.columns = [
            "역",
            "유임 승차",
            "유임 하차",
            "무임 승차",
            "무임 하차",
            "무임 비율(%)"
        ]

        st.dataframe(
            display_df,
            use_container_width=True,
            hide_index=True
        )

    else:

        st.warning("표시할 데이터가 없습니다.")


# =====================================================
# TAB 2. 시간대별 1위
# =====================================================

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
            "분석할 시간대를 선택하세요.",
            min_value=0,
            max_value=len(hours) - 1,
            value=min(8, len(hours) - 1),
            step=1
        )

        selected_hour = hours.iloc[hour_index]

        selected_data = station_data[
            station_data["시간순서"]
            == selected_hour["시간순서"]
        ].copy()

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
                label=top_in["역"],
                value=f"{top_in['승차']:,.0f}명"
            )

        with col2:

            st.markdown("#### 🚉 하차 1위")

            st.metric(
                label=top_out["역"],
                value=f"{top_out['하차']:,.0f}명"
            )

        col1, col2 = st.columns(2)

        with col1:

            top10_in = selected_data.nlargest(
                10, "승차"
            ).sort_values("승차")

            fig_in = px.bar(
                top10_in,
                x="승차",
                y="역",
                orientation="h",
                title="승차 인원 TOP 10",
                labels={
                    "승차": "승차 인원(명)",
                    "역": ""
                }
            )

            st.plotly_chart(
                fig_in,
                use_container_width=True
            )

        with col2:

            top10_out = selected_data.nlargest(
                10, "하차"
            ).sort_values("하차")

            fig_out = px.bar(
                top10_out,
                x="하차",
                y="역",
                orientation="h",
                title="하차 인원 TOP 10",
                labels={
                    "하차": "하차 인원(명)",
                    "역": ""
                }
            )

            st.plotly_chart(
                fig_out,
                use_container_width=True
            )

    else:

        st.warning("시간대 데이터가 없습니다.")


# =====================================================
# TAB 3. 10년 변화
# =====================================================

with tab3:

    st.subheader("📈 역별 월간 유동 인구 변화")

    st.caption(
        "승차 인원과 하차 인원을 합산한 월별 유동 인구입니다."
    )

    station_list = sorted(
        time_data["역"].dropna().unique().tolist()
    )

    if station_list:

        default_index = (
            station_list.index("강남")
            if "강남" in station_list
            else 0
        )

        selected_station = st.selectbox(
            "분석할 역을 선택하세요.",
            station_list,
            index=default_index
        )

        station_month = time_data[
            time_data["역"] == selected_station
        ].copy()

        # 환승역 합산 후 월별 집계
        station_month = station_month.groupby(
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

        # 최근 10년만 표시
        latest_month = station_month["월"].max()

        start_month = (
            latest_month - pd.DateOffset(years=10)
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

            # 유동 인구 그래프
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
                hovermode="x unified",
                xaxis_title="연월",
                yaxis_title="승차 + 하차(명)"
            )

            st.plotly_chart(
                fig,
                use_container_width=True
            )

            # 승차/하차 비교
            fig2 = px.line(
                station_month,
                x="월",
                y=["승차", "하차"],
                markers=True,
                title=f"{selected_station}역 승차·하차 비교",
                labels={
                    "월": "연월",
                    "value": "인원(명)",
                    "variable": "구분"
                }
            )

            fig2.update_layout(
                hovermode="x unified"
            )

            st.plotly_chart(
                fig2,
                use_container_width=True
            )

            # 상세 데이터
            st.markdown("#### 월별 상세 데이터")

            display_month = station_month.copy()

            display_month["월"] = (
                display_month["월"].dt.strftime("%Y-%m")
            )

            display_month.columns = [
                "월",
                "승차 인원",
                "하차 인원",
                "유동 인구"
            ]

            st.dataframe(
                display_month,
                use_container_width=True,
                hide_index=True
            )

        else:

            st.warning("선택한 역의 데이터가 없습니다.")

    else:

        st.warning("분석할 역이 없습니다.")


# =====================================================
# 8. 하단 정보
# =====================================================

st.divider()

st.caption(
    "데이터 출처: greatsong/modudata GitHub | "
    "분석 대상: 서울 지하철 1~9호선 | "
    "데이터 캐시: 1시간"
)

        ["월", "호선", "역", "시간순서", "시간대", "승차", "하차"]
    ]

    return result

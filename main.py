
import re
import pandas as pd
import streamlit as st
import plotly.express as px


# =====================================================
# 1. 기본 설정
# =====================================================

st.set_page_config(
    page_title="서울 지하철 데이터 대시보드",
    page_icon="🚇",
    layout="wide"
)

PAY_URL = (
    "https://raw.githubusercontent.com/greatsong/"
    "modudata/main/data/subway_pay.csv"
)

TIME_URL = (
    "https://raw.githubusercontent.com/greatsong/"
    "modudata/main/data/subway_time.csv"
)

st.title("🚇 서울 지하철 데이터 대시보드")
st.caption("서울 지하철 1~9호선 | 월별 이용객 데이터 분석")


# =====================================================
# 2. 공통 전처리 함수
# =====================================================

def clean_station(value):
    """역 이름 뒤 괄호와 괄호 안의 부제 제거"""
    if pd.isna(value):
        return ""
    return re.sub(r"\s*\([^)]*\)", "", str(value)).strip()


def clean_number(series):
    """쉼표가 포함된 숫자를 정수형으로 변환"""
    return pd.to_numeric(
        series.astype(str).str.replace(",", "", regex=False),
        errors="coerce"
    ).fillna(0)


def normalize_month(series):
    """다양한 날짜 형식을 YYYY-MM 형태로 통일"""
    values = series.astype(str).str.strip()

    # YYYYMM 형식
    values = values.str.replace(r"^(\d{4})(\d{2})$", r"\1-\2", regex=True)

    # YYYY-MM-DD 형식
    values = values.str.replace(
        r"^(\d{4}-\d{2})-\d{2}$", r"\1", regex=True
    )

    return pd.to_datetime(
        values, format="%Y-%m", errors="coerce"
    )


def find_column(df, candidates):
    """컬럼 이름을 후보 목록에서 자동 탐색"""
    normalized = {
        re.sub(r"[\s_\-]", "", str(col)).lower(): col
        for col in df.columns
    }

    for candidate in candidates:
        key = re.sub(r"[\s_\-]", "", candidate).lower()
        if key in normalized:
            return normalized[key]

    return None


def normalize_line(series):
    """1~9호선 이외의 노선 제외"""
    values = series.astype(str).str.strip()
    numbers = values.str.extract(r"([1-9])호선", expand=False)
    return numbers


# =====================================================
# 3. CSV 데이터 불러오기
#    캐시를 적용하여 반복 다운로드 방지
# =====================================================

@st.cache_data(ttl=3600)
def read_csv_url(url):
    """GitHub Raw CSV 읽기"""
    errors = []

    for encoding in ["utf-8-sig", "cp949", "euc-kr"]:
        try:
            return pd.read_csv(
                url,
                encoding=encoding,
                low_memory=False
            )
        except Exception as e:
            errors.append(str(e))

    raise ValueError("CSV 파일을 읽지 못했습니다: " + " / ".join(errors))


@st.cache_data(ttl=3600)
def load_pay_data():
    """유무임 승하차 데이터 전처리"""

    df = read_csv_url(PAY_URL)

    month_col = find_column(
        df, ["사용월", "년월", "수송월", "운행일자"]
    )
    line_col = find_column(
        df, ["호선명", "호선", "노선명"]
    )
    station_col = find_column(
        df, ["역명", "역", "지하철역"]
    )

    if month_col is None or line_col is None or station_col is None:
        raise ValueError(
            "유무임 데이터에서 월, 호선, 역명 컬럼을 찾을 수 없습니다."
        )

    # 승하차 컬럼 탐색
    paid_in_col = find_column(
        df, ["유임승차", "유료승차", "유임승차인원"]
    )
    paid_out_col = find_column(
        df, ["유임하차", "유료하차", "유임하차인원"]
    )
    free_in_col = find_column(
        df, ["무임승차", "무료승차", "무임승차인원"]
    )
    free_out_col = find_column(
        df, ["무임하차", "무료하차", "무임하차인원"]
    )

    # 표준 컬럼을 찾지 못했을 때의 위치 기반 처리
    if any(c is None for c in [
        paid_in_col, paid_out_col, free_in_col, free_out_col
    ]):
        if len(df.columns) < 7:
            raise ValueError("유무임 데이터의 승하차 컬럼을 확인해 주세요.")

        paid_in_col = paid_in_col or df.columns[3]
        paid_out_col = paid_out_col or df.columns[4]
        free_in_col = free_in_col or df.columns[5]
        free_out_col = free_out_col or df.columns[6]

    result = pd.DataFrame({
        "월": normalize_month(df[month_col]),
        "호선": normalize_line(df[line_col]),
        "역": df[station_col].apply(clean_station),
        "유임승차": clean_number(df[paid_in_col]),
        "유임하차": clean_number(df[paid_out_col]),
        "무임승차": clean_number(df[free_in_col]),
        "무임하차": clean_number(df[free_out_col])
    })

    result = result.dropna(subset=["월", "호선"])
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
        result["무임승차"] + result["무임하차"]
    )

    return result


# =====================================================
# 4. 시간대별 승하차 데이터 읽기
# =====================================================

@st.cache_data(ttl=3600)
def load_time_data():
    """시간대별 CSV의 2단 헤더 및 일반 헤더 처리"""

    errors = []
    raw = None

    for encoding in ["utf-8-sig", "cp949", "euc-kr"]:
        try:
            raw = pd.read_csv(
                TIME_URL,
                encoding=encoding,
                header=None,
                low_memory=False
            )
            break
        except Exception as e:
            errors.append(str(e))

    if raw is None:
        raise ValueError("시간대별 CSV를 읽을 수 없습니다.")

    if raw.shape[1] < 6:
        raise ValueError("시간대별 데이터의 컬럼 수가 부족합니다.")

    first_row = raw.iloc[0].fillna("").astype(str).tolist()

    # 2단 헤더인지 확인
    second_row = (
        raw.iloc[1].fillna("").astype(str).tolist()
        if len(raw) > 1 else []
    )

    is_two_header = (
        any("승차" in x or "하차" in x for x in second_row)
        and any("호선" in x for x in first_row[:4])
    )

    if is_two_header:
        headers = first_row[:4]
        time_headers = []
        last_time = ""

        for i in range(4, raw.shape[1]):
            label = first_row[i].strip()

            if label and label.lower() != "nan":
                last_time = label

            direction = second_row[i].strip()

            if direction not in ["승차", "하차"]:
                direction = "승차" if (i - 4) % 2 == 0 else "하차"

            time_headers.append(f"{last_time}_{direction}")

        columns = headers + time_headers
        df = raw.iloc[2:].copy()
        df.columns = columns

    else:
        df = raw.iloc[1:].copy()
        df.columns = first_row

    # 첫 4개 기본 컬럼 찾기
    month_col = find_column(df, ["사용월", "년월", "월"])
    line_col = find_column(df, ["호선명", "호선", "노선명"])
    station_col = find_column(
        df, ["지하철역", "역명", "역"]
    )

    # 시간 데이터는 일반적으로 앞의 4개 컬럼 뒤에 위치
    if month_col is None:
        month_col = df.columns[0]
    if line_col is None:
        line_col = df.columns[1]
    if station_col is None:
        station_col = df.columns[3]

    time_columns = list(df.columns[4:])

    # 승차 및 하차 컬럼을 시간대별로 짝지음
    records = []

    for _, row in df.iterrows():

        month = normalize_month(
            pd.Series([row[month_col]])
        ).iloc[0]

        line = normalize_line(
            pd.Series([row[line_col]])
        ).iloc[0]

        station = clean_station(row[station_col])

        if pd.isna(month) or pd.isna(line) or not station:
            continue

        values = [
            clean_number(pd.Series([row[col]])).iloc[0]
            for col in time_columns
        ]

        for i in range(0, len(values) - 1, 2):
            hour_label = str(time_columns[i])

            # 시간대 표시 이름 정리
            hour_label = re.sub(
                r"_(승차|하차)$", "", hour_label
            )
            hour_label = re.sub(
                r"\.1$", "", hour_label
            )

            records.append({
                "월": month,
                "호선": line,
                "역": station,
                "시간순서": i // 2,
                "시간대": hour_label,
                "승차": values[i],
                "하차": values[i + 1]
            })

    result = pd.DataFrame(records)

    if result.empty:
        raise ValueError("시간대별 데이터를 전처리한 결과가 비어 있습니다.")

    result = result[
        result["호선"].isin(list("123456789"))
    ].copy()

    return result


# =====================================================
# 5. 데이터 로딩 및 최신 월 확인
# =====================================================

try:
    pay = load_pay_data()
    time_data = load_time_data()

    latest_pay = pay["월"].max()
    latest_time = time_data["월"].max()

except Exception as e:
    st.error(f"데이터를 불러오는 중 오류가 발생했습니다: {e}")
    st.stop()


# =====================================================
# 6. 탭 구성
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

    st.subheader("무임 승하차 비율 TOP 역")

    st.caption(
        f"분석 기준월: {latest_pay.strftime('%Y년 %m월')}"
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

    # 최신 월만 추출
    df = pay[pay["월"] == latest_pay].copy()

    # 환승역 통합 여부
    if merge_transfer:
        group_cols = ["역"]
    else:
        group_cols = ["호선", "역"]

    ranking = (
        df.groupby(group_cols, as_index=False)[
            ["유임승차", "유임하차", "무임승차", "무임하차"]
        ].sum()
    )

    ranking["전체승하차"] = (
        ranking["유임승차"]
        + ranking["유임하차"]
        + ranking["무임승차"]
        + ranking["무임하차"]
    )

    ranking["무임승하차"] = (
        ranking["무임승차"] + ranking["무임하차"]
    )

    ranking["무임비율"] = (
        ranking["무임승하차"]
        / ranking["전체승하차"].replace(0, pd.NA)
        * 100
    )

    ranking = ranking.dropna(subset=["무임비율"])
    ranking = ranking.sort_values(
        "무임비율", ascending=False
    ).head(top_n)

    ranking["역 표시"] = (
        ranking["역"]
        if merge_transfer
        else ranking["호선"] + " · " + ranking["역"]
    )

    col1, col2 = st.columns(2)

    with col1:
        st.metric("분석 역 개수", f"{len(ranking):,}개")

    with col2:
        st.metric(
            "1위 무임 비율",
            f"{ranking['무임비율'].max():.2f}%"
            if not ranking.empty else "-"
        )

    fig = px.bar(
        ranking.sort_values("무임비율"),
        x="무임비율",
        y="역 표시",
        orientation="h",
        text=ranking.sort_values("무임비율")["무임비율"].map(
            lambda x: f"{x:.2f}%"
        ),
        title="역별 무임 승하차 비율",
        labels={
            "무임비율": "무임 비율(%)",
            "역 표시": "역"
        }
    )

    fig.update_layout(
        height=max(450, top_n * 38),
        yaxis_title="",
        xaxis_title="무임 비율(%)",
        showlegend=False
    )

    st.plotly_chart(fig, use_container_width=True)

    st.markdown("#### 순위 상세 데이터")

    display_cols = [
        "역 표시",
        "유임승차",
        "유임하차",
        "무임승차",
        "무임하차",
        "무임비율"
    ]

    display_df = ranking[display_cols].copy()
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


# =====================================================
# TAB 2. 시간대별 1위
# =====================================================

with tab2:

    st.subheader("시간대별 승차·하차 1위 역")

    st.caption(
        f"분석 기준월: {latest_time.strftime('%Y년 %m월')}"
    )

    df = time_data[
        time_data["월"] == latest_time
    ].copy()

    # 같은 이름의 환승역은 노선별로 합산
    station_data = (
        df.groupby(
            ["시간순서", "시간대", "역"],
            as_index=False
        )[["승차", "하차"]].sum()
    )

    hours = (
        station_data[
            ["시간순서", "시간대"]
        ]
        .drop_duplicates()
        .sort_values("시간순서")
    )

    hour_index = st.slider(
        "분석할 시간대를 선택하세요.",
        min_value=0,
        max_value=len(hours) - 1,
        value=min(8, len(hours) - 1),
        step=1
    )

    selected_hour = hours.iloc[hour_index]

    selected_data = station_data[
        station_data["시간순서"] == selected_hour["시간순서"]
    ].copy()

    # 승차 1위
    top_in = selected_data.loc[
        selected_data["승차"].idxmax()
    ]

    # 하차 1위
    top_out = selected_data.loc[
        selected_data["하차"].idxmax()
    ]

    st.markdown(
        f"### 🕒 {selected_hour['시간대']} 기준"
    )

    col1, col2 = st.columns(2)

    with col1:
        st.markdown("#### 🚉 승차 인원 1위")

        st.metric(
            label=top_in["역"],
            value=f"{top_in['승차']:,.0f}명"
        )

    with col2:
        st.markdown("#### 🚉 하차 인원 1위")

        st.metric(
            label=top_out["역"],
            value=f"{top_out['하차']:,.0f}명"
        )

    # 승차·하차 TOP 10
    col1, col2 = st.columns(2)

    with col1:
        top10_in = selected_data.nlargest(10, "승차")

        fig_in = px.bar(
            top10_in.sort_values("승차"),
            x="승차",
            y="역",
            orientation="h",
            title="승차 인원 TOP 10",
            labels={"승차": "승차 인원(명)", "역": ""}
        )

        st.plotly_chart(
            fig_in,
            use_container_width=True
        )

    with col2:
        top10_out = selected_data.nlargest(10, "하차")

        fig_out = px.bar(
            top10_out.sort_values("하차"),
            x="하차",
            y="역",
            orientation="h",
            title="하차 인원 TOP 10",
            labels={"하차": "하차 인원(명)", "역": ""}
        )

        st.plotly_chart(
            fig_out,
            use_container_width=True
        )


# =====================================================
# TAB 3. 10년 변화
# =====================================================

with tab3:

    st.subheader("역별 월간 유동 인구 변화")

    st.caption(
        "월별 승차 인원과 하차 인원을 합산하여 "
        "역별 유동 인구 변화를 확인합니다."
    )

    # 환승역 통합 기준으로 역 목록 생성
    station_list = sorted(
        time_data["역"].dropna().unique().tolist()
    )

    selected_station = st.selectbox(
        "분석할 역을 선택하세요.",
        station_list,
        index=station_list.index("강남")
        if "강남" in station_list else 0
    )

    # 선택한 역의 모든 노선 데이터 합산
    station_month = time_data[
        time_data["역"] == selected_station
    ].copy()

    station_month = (
        station_month.groupby(
            "월", as_index=False
        )[["승차", "하차"]].sum()
    )

    station_month["유동인구"] = (
        station_month["승차"] + station_month["하차"]
    )

    station_month = station_month.sort_values("월")

    if station_month.empty:
        st.warning("선택한 역의 데이터가 없습니다.")

    else:

        first_month = station_month["월"].min()
        last_month = station_month["월"].max()

        col1, col2, col3 = st.columns(3)

        with col1:
            st.metric(
                "분석 역",
                selected_station
            )

        with col2:
            st.metric(
                "데이터 시작",
                first_month.strftime("%Y년 %m월")
            )

        with col3:
            st.metric(
                "데이터 종료",
                last_month.strftime("%Y년 %m월")
            )

        # 월별 유동 인구 그래프
        fig = px.line(
            station_month,
            x="월",
            y="유동인구",
            markers=True,
            title=f"{selected_station}역 월별 유동 인구 변화",
            labels={
                "월": "연월",
                "유동인구": "승차 + 하차 인원(명)"
            }
        )

        fig.update_layout(
            hovermode="x unified",
            xaxis_title="연월",
            yaxis_title="유동 인구(명)"
        )

        st.plotly_chart(
            fig,
            use_container_width=True
        )

        # 승차와 하차 별도 그래프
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

        st.plotly_chart(
            fig2,
            use_container_width=True
        )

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


# =====================================================
# 7. 하단 정보
# =====================================================

st.divider()

st.caption(
    "데이터 출처: greatsong/modudata GitHub | "
    "분석 대상: 서울 지하철 1~9호선"
)

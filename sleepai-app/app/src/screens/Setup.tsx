import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { store } from '../api';
import { Icon } from '../icons';
import { Screen } from '../ui';

export default function Setup() {
  const nav = useNavigate();
  const [agree, setAgree] = useState(false);
  return (
    <Screen>
      <Icon name="moon" className="hero-mark" />
      <h1 className="hero-h">침대 옆 센서가 잠든 시간을 세고, 목표만큼 자면 깨워 드려요.</h1>
      <div className="list facts-list">
        <div className="li">
          <Icon name="bed" />
          <span><b>측정하는 것</b><span>침대에 있는지, 호흡·심박·움직임. 수면 기록과 알람 설정.</span></span>
        </div>
        <div className="li">
          <Icon name="house" />
          <span>
            <b>저장하는 곳</b>
            <span>
              측정값과 기록은 집 안의 보드에 저장돼요. 앱엔 연결 정보와, 집 밖에서도 볼 수 있도록
              최근 14일 기록의 사본만 남고, 연결을 해제하면 지워져요.
            </span>
          </span>
        </div>
        <div className="li">
          <Icon name="link" />
          <span><b>SmartThings</b><span>자동화에 필요한 상태만 전달해요.</span></span>
        </div>
      </div>
      <p className="small muted">수면 기록은 비의료 참고 정보이며, 진단이나 치료에 쓰이지 않아요.</p>
      <div className="dock">
        <label className="agree">
          <input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} />
          위 내용을 확인했고 동의해요
        </label>
        <button
          className="btn primary"
          disabled={!agree}
          onClick={() => { store.setupDone = true; nav('/search', { replace: true }); }}
        >
          시작하기
        </button>
      </div>
    </Screen>
  );
}

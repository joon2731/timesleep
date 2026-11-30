import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { store } from '../api';
import { Card, Screen } from '../ui';

export default function Setup() {
  const nav = useNavigate();
  const [agree, setAgree] = useState(false);
  return (
    <Screen title="sleep ai 시작하기">
      <p className="lead">침대 옆 센서로 수면을 기록하고, 목표만큼 잤을 때 깨워 드려요.</p>
      <Card label="수집하는 정보">
        <ul className="plain">
          <li>침대에 있는지, 호흡·심박·움직임 측정값</li>
          <li>수면 세션 기록과 알람 설정</li>
        </ul>
      </Card>
      <Card label="보관 방식">
        <ul className="plain">
          <li>측정값과 기록은 집 안의 보드에 저장돼요.</li>
          <li>앱에는 연결 정보와, 집 밖에서도 볼 수 있도록 최근 14일 기록의 사본이 저장돼요. 연결을 해제하면 지워져요.</li>
          <li>SmartThings에는 자동화에 필요한 상태만 전달돼요.</li>
        </ul>
      </Card>
      <Card label="알아두기" tone="tint">
        수면 기록은 비의료 참고 정보이며, 진단이나 치료에 쓰이지 않아요.
      </Card>
      <label className="check">
        <input type="checkbox" checked={agree} onChange={(e) => setAgree(e.target.checked)} />
        위 내용을 확인했고 동의해요
      </label>
      <button
        className="btn primary big"
        disabled={!agree}
        onClick={() => { store.setupDone = true; nav('/search', { replace: true }); }}
      >
        시작하기
      </button>
    </Screen>
  );
}

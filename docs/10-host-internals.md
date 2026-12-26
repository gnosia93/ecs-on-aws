# Module 10. EC2 호스트 내부

## 목표

- ECS 컨테이너 인스턴스에 직접 들어가서 **ECS Agent, ecs-init, Docker, CNI, cgroup**이 어떻게 맞물리는지 확인합니다.
- awsvpc 태스크의 **네트워크 네임스페이스**와 pause 컨테이너를 직접 봅니다.
- 태스크 CPU 리밋이 **cgroup 스로틀링**으로 어떻게 구현되는지 측정합니다.
- **ECS Agent가 끊겼을 때** 실행 중인 태스크와 컨트롤 플레인이 어떻게 반응하는지 실험합니다.

> 사전 조건: api를 EC2 Capacity Provider로 옮깁니다 (Module 3).
> ```hcl
> api_capacity = "ec2"
> ```
> 인스턴스 경로는 ECS-optimized **AL2023** AMI 기준입니다. 다른 AMI나 Bottlerocket은 구조가 다릅니다.

## 10.1 인스턴스 접속

```bash
source scripts/env.sh
CI=$(aws ecs list-container-instances --cluster $CLUSTER --query 'containerInstanceArns[0]' --output text)
IID=$(aws ecs describe-container-instances --cluster $CLUSTER --container-instances $CI \
  --query 'containerInstances[0].ec2InstanceId' --output text)
aws ssm start-session --target $IID
```

이하 명령은 **인스턴스 안에서** 실행합니다.

```sh
sudo -i
```

## 10.2 ecs-init과 ECS Agent

```sh
systemctl status ecs --no-pager          # ecs-init (systemd 서비스)
docker ps --filter name=ecs-agent        # 실제 Agent 는 컨테이너로 실행된다
cat /etc/ecs/ecs.config                  # Module 1 의 user_data 가 쓴 설정
tail -n 30 /var/log/ecs/ecs-init.log
tail -n 50 /var/log/ecs/ecs-agent.log
```

| 구성 요소 | 역할 |
| --- | --- |
| `ecs-init` | systemd 서비스. Agent 컨테이너 이미지를 로드하고 실행, 재시작, 호스트 사전 설정(iptables 등) |
| `ecs-agent` | 컨트롤 플레인과 WebSocket(ACS)으로 통신. 태스크 상태를 조정(reconcile)하고 Docker를 호출 |
| CNI 플러그인 | awsvpc 태스크의 ENI를 네임스페이스로 옮기고, credentials/metadata용 브리지를 구성 |

### Agent introspection API

```sh
curl -s localhost:51678/v1/metadata | python3 -m json.tool
curl -s localhost:51678/v1/tasks    | python3 -m json.tool | head -60
```

❓ 이 API는 호스트에서만 접근할 수 있습니다. awsvpc 태스크 안에서 `localhost:51678`을 호출하면 어떻게 될까요? 그 이유는?

## 10.3 awsvpc 태스크의 네트워크 구조

```sh
docker ps --format '{{.Names}}\t{{.Image}}' | grep -v ecs-agent
```

태스크마다 **`internalecspause`** 이름이 붙은 컨테이너가 하나씩 있습니다. pause 컨테이너가 네트워크 네임스페이스를 소유하고, 앱 컨테이너들은 그 네임스페이스에 합류합니다.

```sh
PAUSE=$(docker ps --format '{{.Names}}' | grep internalecspause | head -1)
PID=$(docker inspect -f '{{.State.Pid}}' $PAUSE)

ip -br link                        # 호스트: 태스크 ENI 가 안 보인다 (네임스페이스로 이동됨)
nsenter -t $PID -n ip -br addr     # 태스크 네임스페이스: ENI(eth0) + 브리지 인터페이스
nsenter -t $PID -n ip route
```

❓ **생각해보기**
1. 태스크 네임스페이스에 인터페이스가 **두 개** 보이나요? 하나는 VPC ENI, 다른 하나는 무엇에 쓰일까요? (`169.254.170.2` 자격증명 엔드포인트로 가는 route를 확인하세요.)
2. Module 3에서 trunking을 켰다면, 태스크 인터페이스가 VLAN 기반 branch ENI로 보이나요? 호스트의 trunk ENI는 어떤 이름으로 보이나요?
3. `ECS_AWSVPC_BLOCK_IMDS=true`(Module 1)는 어디에 구현되어 있을까요? (이 설정 때문에 SDK가 IMDS로 리전을 찾지 못해 `NoRegionError`가 나는 부작용은 Module 7 참고) `nsenter -t $PID -n ip route`와 `iptables` 규칙에서 `169.254.169.254`를 찾아 보세요.

## 10.4 cgroup v2와 CPU 스로틀링

```sh
systemd-cgls --no-pager | grep -i -A3 ecs | head -30
find /sys/fs/cgroup -maxdepth 2 -iname '*ecs*' | head
```

api 태스크의 cgroup 디렉터리를 찾아서 리밋을 확인합니다.

```sh
# 컨테이너 이름 규칙: ecs-<family>-<revision>-<containerName>-<hash>
CID=$(docker ps --format '{{.ID}} {{.Names}}' | grep -E -- '-api-[0-9]+-api-' | head -1 | cut -d' ' -f1)
CG=$(dirname /sys/fs/cgroup$(cat /proc/$(docker inspect -f '{{.State.Pid}}' $CID)/cgroup | cut -d: -f3))
echo $CG
# 컨테이너 cgroup 의 부모가 태스크 cgroup 이다 (태스크 레벨 리밋이 걸리는 곳)
cat $CG/cpu.max      # "<quota> <period>"  태스크 CPU 512 = 0.5 vCPU
cat $CG/memory.max   # 태스크 메모리 1024 MiB
cat $CG/cpu.stat     # nr_throttled, throttled_usec
```

🧪 **실험**: 로컬 터미널에서 CPU 부하를 걸고, 인스턴스에서 `cpu.stat`을 관찰하세요.

```bash
# 로컬
python3 scripts/loadgen.py --url "$ALB/burn?ms=200" --concurrency 20 --duration 120
```

```sh
# 인스턴스
watch -n 2 "grep -E 'nr_throttled|throttled_usec' $CG/cpu.stat"
```

❓ **심화 질문**
1. 인스턴스에 남는 CPU가 있어도 태스크는 0.5 vCPU에서 스로틀됩니다. 태스크 레벨 `cpu`와 컨테이너 레벨 `cpu`(상대 가중치, cpu.weight)의 차이는?
2. 지연에 민감한 API에서 **CFS 스로틀링**은 p99 지연에 어떤 영향을 줄까요? 평균 CPU 사용률이 40%인데도 스로틀이 생길 수 있는 이유는? (100ms period 안의 burst)
3. Module 8 시나리오 4(OOM)에서 본 `exitCode 137`은 이 계층의 어느 `memory.max`에서 발생한 걸까요? 태스크 레벨일까요, 컨테이너 레벨일까요?

## 10.5 Agent 단절 실험

```sh
# 인스턴스
systemctl stop ecs
```

```bash
# 로컬: 컨트롤 플레인 관점
aws ecs describe-container-instances --cluster $CLUSTER --container-instances $CI \
  --query 'containerInstances[0].{agentConnected:agentConnected,status:status,running:runningTasksCount}'
for i in $(seq 1 10); do curl -s -o /dev/null -w "%{http_code} " $ALB/products; done; echo
```

관찰할 것:
- `agentConnected = false`가 되나요? 실행 중이던 태스크와 트래픽은 어떻게 되나요?
- 이 상태에서 `aws ecs update-service --desired-count`로 태스크를 늘리면 이 인스턴스에 배치되나요?
- 이 상태에서 태스크를 `stop-task`하면 어떻게 되나요?

```sh
# 인스턴스: 복구
systemctl start ecs
tail -f /var/log/ecs/ecs-agent.log    # 재연결 후 상태 reconcile 로그 확인
```

❓ **생각해보기**: Agent가 끊겨도 데이터 플레인(컨테이너)은 계속 동작합니다. 이 설계의 장점은 무엇이고, 운영에서는 어떤 위험이 있을까요?
(예: 배포가 그 인스턴스에서만 진행되지 않음, 오래된 태스크가 남음. `agentConnected`에 알람을 걸어야 하는 이유)

## 10.6 디버그 로그와 로그 수집

```sh
# Agent 디버그 로그 (재시작 필요, 확인 후 되돌릴 것)
echo "ECS_LOGLEVEL=debug" >> /etc/ecs/ecs.config && systemctl restart ecs
```

AWS Support에 케이스를 열 때는 [amazon-ecs-logs-collector](https://github.com/aws/amazon-ecs-logs-collector)로 Agent, Docker, 시스템 로그를 한 번에 수집합니다.

## 10.7 원복

```sh
sed -i '/ECS_LOGLEVEL=debug/d' /etc/ecs/ecs.config && systemctl restart ecs
exit
```

```hcl
api_capacity = "fargate"
```

## ✅ 체크포인트

- [ ] pause 컨테이너의 네트워크 네임스페이스에 들어가 태스크 ENI를 확인했다.
- [ ] 부하 중에 cgroup `cpu.stat`의 throttling 카운터가 증가하는 것을 확인했다.
- [ ] Agent 단절 상태에서 태스크, 트래픽, 스케줄링이 각각 어떻게 되는지 설명할 수 있다.

---
➡️ 다음: [Module 11. 규모와 한계](11-scale-limits.md)

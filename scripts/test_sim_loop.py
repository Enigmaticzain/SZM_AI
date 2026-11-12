#!/usr/bin/env python3
import torch
import mujoco
from ai_service.ai.rl_engine.envs.mujoco_env import SZMMuJoCoEnv

def main():
    env = SZMMuJoCoEnv(num_envs=16)
    env.reset()
    for step in range(100):
        actions = torch.randn(16, 2, device=env.device)  # shape [16, 2]
        obs, reward, done = env.step(actions)
        print(f"Step {step+1:03d}: obs shape {obs.shape}, mean obs {obs.mean():.4f}, mean reward {reward.mean():.4f}")

if __name__ == "__main__":
    main()